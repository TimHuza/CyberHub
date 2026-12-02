from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import CreateQuizForm, UploadQuizForm
from .models import Question, Quiz, QuizRequest
from .services import QuizImportError, QuizRequestError, count_correct, create_quiz_request, delete_quiz_request, import_quiz, importable_requests, is_correct_choice, mark_ready_requests, toggle_pin


def _notes_tree(form):
    """Rows for the Choose Notes box: folders in tree order (each parent before its children) with their notes.

    Each row says which boxes were ticked, so a form sent back with errors keeps the user's choices.
    """
    ticked_folders = {str(value) for value in form["folder_ids"].value() or []}
    ticked_notes = {str(value) for value in form["note_ids"].value() or []}
    children = defaultdict(list)
    for folder in form.user_folders:
        children[folder.parent_id].append(folder)
    notes_by_folder = defaultdict(list)
    for note in form.user_notes:
        notes_by_folder[note.folder_id].append({"note": note, "checked": str(note.id) in ticked_notes})

    rows = []

    def add_folders(parent_id, depth):
        for folder in children[parent_id]:
            rows.append({"folder": folder, "depth": depth, "checked": str(folder.id) in ticked_folders, "notes": notes_by_folder[folder.id]})
            add_folders(folder.id, depth + 1)

    add_folders(None, 0)
    return rows


def _render_quiz_list(request, form, open_create_modal=False):
    """The Quiz page. open_create_modal re-opens the pop-up so the user sees their errors."""
    # First, so the table and the Upload pop-up already see quizzes Codex finished since the last visit.
    mark_ready_requests(request.user)
    # select_related("quiz"): one query for the table, instead of one more per row for the Enter link.
    # Pinned quizzes first; rows without a quiz yet (NULL) count as not pinned.
    quiz_requests = QuizRequest.objects.filter(user=request.user).select_related("quiz").order_by(F("quiz__is_pinned").desc(nulls_last=True), "-created_at")
    # The same list UploadQuizForm accepts, so the pop-up only offers quizzes that will pass the form.
    upload_requests = list(importable_requests(request.user))
    context = {"form": form, "notes_tree": _notes_tree(form), "quiz_requests": quiz_requests, "upload_requests": upload_requests, "open_create_modal": open_create_modal}
    return render(request, "quizzes/quiz_list.html", context)


@login_required
@require_GET
def quiz_list(request):
    """Show the user's quiz requests and an empty Create Quiz form."""
    return _render_quiz_list(request, CreateQuizForm(user=request.user))


@login_required
@require_POST
def quiz_create(request):
    """Handle the Create Quiz pop-up: validate, write the request for Codex, then go back to the list."""
    form = CreateQuizForm(request.POST, user=request.user)
    if form.is_valid():
        try:
            quiz_request = create_quiz_request(request.user, **form.cleaned_data)
        except QuizRequestError as error:
            # The service's messages are written to be safe to show (see QuizRequestError).
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Quiz “{quiz_request.name}” was created.")
            return redirect("quizzes:list")
    # Not redirecting here on purpose: re-rendering keeps what the user typed and shows the errors.
    return _render_quiz_list(request, form, open_create_modal=True)


@login_required
@require_POST
def quiz_upload(request):
    """Handle the Upload Quiz pop-up: import the chosen quiz file, then go back to the list."""
    form = UploadQuizForm(request.POST, user=request.user)
    if not form.is_valid():
        # Happens if the quiz stopped being importable after the page loaded (or the page was edited).
        messages.error(request, "That quiz is not ready to import. Refresh the page and try again.")
        return redirect("quizzes:list")
    quiz_request = form.cleaned_data["quiz_request"]
    try:
        quiz = import_quiz(request.user, quiz_request.id)
    except QuizImportError as error:
        if error.problems:
            # The full list is saved on the request and shown under Details in the table.
            messages.error(request, f"Could not import “{quiz_request.name}”: the quiz file has problems. See Details in the table.")
        else:
            messages.error(request, f"Could not import “{quiz_request.name}”: {error}")
    else:
        messages.success(request, f"Quiz “{quiz.name}” was imported.")
    # Always redirect after a POST, so refreshing the page can't import twice.
    return redirect("quizzes:list")


@login_required
@require_GET
def quiz_detail(request, pk):
    """Enter: the start page. Shows what the quiz is about and how many questions of each type, never the questions themselves."""
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    # One GROUP BY query: {"multiple-choice": 7, "true-or-false": 3}. order_by() clears Question's default
    # ordering, which would otherwise be added to the grouping and split the counts.
    counts = dict(quiz.questions.values_list("question_type").annotate(count=Count("id")).order_by())
    type_counts = [(Question.QuestionType(question_type).label, count) for question_type, count in counts.items()]
    return render(request, "quizzes/quiz_detail.html", {"quiz": quiz, "total": sum(counts.values()), "type_counts": type_counts})


# ---------- Taking a quiz ----------
# Progress lives in the session (stored in the database; the browser only holds the session ID, so it
# can't be edited by the user): {"position": index of the current question, "answers": {question id: choice id}}.
# Session data is JSON, so the question IDs used as keys are strings there.

def _progress_key(quiz_id: int) -> str:
    return f"qef_take_{quiz_id}"


@login_required
@require_POST
def quiz_start(request, pk):
    """Start (or restart) a quiz from the first question."""
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    request.session[_progress_key(quiz.id)] = {"position": 0, "answers": {}}
    return redirect("quizzes:take", pk=quiz.id)


@login_required
@require_http_methods(["GET", "POST"])
def quiz_take(request, pk):
    """GET: show the current question (with feedback once answered). POST: answer it with one option."""
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    progress = request.session.get(_progress_key(quiz.id))
    questions = list(quiz.questions.prefetch_related("choices"))
    if progress is None or not questions:
        return redirect("quizzes:detail", pk=quiz.id)
    position = progress["position"]
    if position >= len(questions):
        return redirect("quizzes:result", pk=quiz.id)
    question = questions[position]
    chosen_id = progress["answers"].get(str(question.id))

    if request.method == "POST":
        # A second answer to the same question (e.g. the form sent twice) is ignored: the first one counts.
        if chosen_id is None:
            try:
                choice_id = int(request.POST.get("choice", ""))
            except ValueError:
                choice_id = None
            if choice_id is not None and is_correct_choice(question, choice_id) is not None:
                progress["answers"][str(question.id)] = choice_id
                # Changing a dict inside the session isn't noticed by Django on its own.
                request.session.modified = True
            else:
                messages.error(request, "Choose one of the options.")
        # Redirect so refreshing the page shows the feedback again instead of re-sending the answer.
        return redirect("quizzes:take", pk=quiz.id)

    choices = list(question.choices.all())
    context = {
        "quiz": quiz,
        "question": question,
        "choices": choices,
        "number": position + 1,
        "total": len(questions),
        "is_last": position + 1 == len(questions),
        "answered": chosen_id is not None,
        "chosen_id": chosen_id,
        "answered_correctly": any(choice.id == chosen_id and choice.is_correct for choice in choices),
    }
    return render(request, "quizzes/quiz_take.html", context)


@login_required
@require_POST
def quiz_next(request, pk):
    """Move on to the next question. Only an answered question can be left, so none can be skipped."""
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    progress = request.session.get(_progress_key(quiz.id))
    if progress is None:
        return redirect("quizzes:detail", pk=quiz.id)
    question_ids = list(quiz.questions.values_list("id", flat=True))
    position = progress["position"]
    if position < len(question_ids) and str(question_ids[position]) in progress["answers"]:
        progress["position"] = position + 1
        request.session.modified = True
    # quiz_take sends the user on to the result after the last question.
    return redirect("quizzes:take", pk=quiz.id)


@login_required
@require_GET
def quiz_result(request, pk):
    """The score screen at the end of a quiz."""
    quiz = get_object_or_404(Quiz, pk=pk, user=request.user)
    progress = request.session.get(_progress_key(quiz.id))
    if progress is None:
        return redirect("quizzes:detail", pk=quiz.id)
    total = quiz.questions.count()
    if progress["position"] < total:
        return redirect("quizzes:take", pk=quiz.id)
    answers = {int(question_id): choice_id for question_id, choice_id in progress["answers"].items()}
    return render(request, "quizzes/quiz_result.html", {"quiz": quiz, "score": count_correct(quiz, answers), "total": total})


@login_required
@require_POST
def quiz_pin(request, pk):
    """Pin or unpin a quiz (the 📌 button), then go back to the list."""
    if toggle_pin(request.user, pk) is None:
        raise Http404("Quiz not found.")
    return redirect("quizzes:list")


@login_required
@require_POST
def quiz_request_delete(request, pk):
    """Delete a quiz request, its quiz and its files (after the confirmation pop-up)."""
    name = delete_quiz_request(request.user, pk)
    if name is None:
        raise Http404("Quiz not found.")
    messages.success(request, f"Quiz “{name}” was deleted.")
    return redirect("quizzes:list")
