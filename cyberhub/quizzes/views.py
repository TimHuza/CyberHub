from collections import defaultdict
from random import Random
from secrets import token_hex

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from progress import services as progress_services

from .forms import CreateQuizForm, UploadQuizForm
from .models import Question
from .services import ANSWER_MAX_LENGTH, QuizImportError, QuizRequestError, active_quizzes, active_requests, binned_requests, can_send_to_notebooklm, count_correct, create_quiz_request, delete_quiz_request, grade_answer, import_quiz, importable_requests, mark_ready_requests, move_to_bin, record_attempt, restore_from_bin, retry_notebooklm_request, search_quizzes, toggle_pin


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


def _quiz_request_context(user):
    # Recognize completed files from older requests before building the table and upload form.
    mark_ready_requests(user)
    # select_related("quiz"): one query for the table, instead of one more per row for the Enter link.
    # Pinned quizzes first; rows without a quiz yet (NULL) count as not pinned.
    quiz_requests = list(active_requests(user).select_related("quiz").order_by(F("quiz__is_pinned").desc(nulls_last=True), "-created_at"))
    # The same list UploadQuizForm accepts, so the pop-up only offers quizzes that will pass the form.
    upload_requests = list(importable_requests(user))
    show_notebooklm = can_send_to_notebooklm(user)
    return {
        "quiz_requests": quiz_requests,
        "upload_requests": upload_requests,
        "show_notebooklm": show_notebooklm,
        "quiz_list_state": {
            "rows": [[item.pk, item.status, item.updated_at.isoformat()] for item in quiz_requests],
            "upload_ids": [item.pk for item in upload_requests],
            "show_notebooklm": show_notebooklm,
        },
    }


def _render_quiz_list(request, form, open_create_modal=False):
    """The Quiz page. open_create_modal re-opens the pop-up so the user sees their errors."""
    context = _quiz_request_context(request.user)
    context.update(form=form, notes_tree=_notes_tree(form), open_create_modal=open_create_modal)
    return render(request, "quizzes/quiz_list.html", context)


@login_required
@require_GET
def home(request):
    """QEF Home: the user's quizzes as cards, filtered by the search box (?q=)."""
    # Capped so a huge pasted string isn't sent on into the database query.
    query = request.GET.get("q", "").strip()[:100]
    return render(request, "quizzes/quiz_home.html", {"quizzes": search_quizzes(request.user, query), "query": query})


@login_required
@require_GET
def quiz_list(request):
    """Show the user's quiz requests and an empty Create Quiz form."""
    return _render_quiz_list(request, CreateQuizForm(user=request.user))


@login_required
@require_GET
@never_cache
def quiz_list_updates(request):
    """Return only the user's quiz rows and upload choices for the open quiz page."""
    context = _quiz_request_context(request.user)
    return JsonResponse({
        "state": context["quiz_list_state"],
        "rows_html": render_to_string("quizzes/_quiz_request_rows.html", context, request=request),
        "upload_choices_html": render_to_string("quizzes/_quiz_upload_choices.html", context, request=request),
        "upload_count": len(context["upload_requests"]),
    })


@login_required
@require_POST
def quiz_create(request):
    """Validate and save the Create Quiz request, then return to the list."""
    form = CreateQuizForm(request.POST, user=request.user)
    if form.is_valid():
        try:
            quiz_request = create_quiz_request(request.user, **form.cleaned_data)
        except QuizRequestError as error:
            # The service's messages are written to be safe to show (see QuizRequestError).
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Quiz “{quiz_request.name}” was queued for NotebookLM.")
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
    quiz = get_object_or_404(active_quizzes(request.user), pk=pk)
    # One GROUP BY query: {"multiple-choice": 7, "true-or-false": 3}. order_by() clears Question's default
    # ordering, which would otherwise be added to the grouping and split the counts.
    counts = dict(quiz.questions.values_list("question_type").annotate(count=Count("id")).order_by())
    type_counts = [(Question.QuestionType(question_type).label, count) for question_type, count in counts.items()]
    return render(request, "quizzes/quiz_detail.html", {"quiz": quiz, "total": sum(counts.values()), "type_counts": type_counts})


# ---------- Taking a quiz ----------
# Progress lives in the session (stored in the database; the browser only holds the session ID, so it
# can't be edited by the user). The seed keeps the choice order stable for each question in an attempt.
# Session data is JSON, so the question IDs used as keys are strings there.

def _progress_key(quiz_id: int) -> str:
    return f"qef_take_{quiz_id}"


@login_required
@require_POST
def quiz_start(request, pk):
    """Start (or restart) a quiz from the first question."""
    quiz = get_object_or_404(active_quizzes(request.user), pk=pk)
    request.session[_progress_key(quiz.id)] = {"position": 0, "answers": {}, "choice_seed": token_hex(16)}
    return redirect("quizzes:take", pk=quiz.id)


@login_required
@require_http_methods(["GET", "POST"])
def quiz_take(request, pk):
    """Show the current question, store its first valid answer, and show feedback."""
    quiz = get_object_or_404(active_quizzes(request.user), pk=pk)
    progress = request.session.get(_progress_key(quiz.id))
    questions = list(quiz.questions.prefetch_related("choices"))
    if progress is None or not questions:
        return redirect("quizzes:detail", pk=quiz.id)
    position = progress["position"]
    if position >= len(questions):
        return redirect("quizzes:result", pk=quiz.id)
    question = questions[position]
    answer = progress["answers"].get(str(question.id))
    multiple_select = question.question_type == Question.QuestionType.MULTIPLE_SELECT

    if request.method == "POST":
        # A second answer to the same question (e.g. the form sent twice) is ignored: the first one counts.
        if answer is None:
            if question.expects_text:
                if request.POST.get("question_id") != str(question.id):
                    return redirect("quizzes:take", pk=quiz.id)
                submitted = request.POST.get("answer", "").strip()
                error = f"Enter an answer of 1 to {ANSWER_MAX_LENGTH} characters."
            elif multiple_select:
                try:
                    submitted = [int(value) for value in request.POST.getlist("choice")]
                except ValueError:
                    submitted = None
                error = "Select one or more of the options."
            else:
                try:
                    submitted = int(request.POST.get("choice", ""))
                except ValueError:
                    submitted = None
                error = "Choose one of the options."
            if grade_answer(question, submitted) is not None:
                progress["answers"][str(question.id)] = submitted
                # Changing a dict inside the session isn't noticed by Django on its own.
                request.session.modified = True
            else:
                messages.error(request, error)
        # Redirect so refreshing the page shows the feedback again instead of re-sending the answer.
        return redirect("quizzes:take", pk=quiz.id)

    choices = list(question.choices.all())
    choice_seed = progress.get("choice_seed")
    if choice_seed and question.question_type in (Question.QuestionType.MULTIPLE_CHOICE, Question.QuestionType.MULTIPLE_SELECT):
        Random(f"{choice_seed}:{question.id}").shuffle(choices)

    context = {
        "quiz": quiz,
        "question": question,
        "choices": choices,
        "multiple_select": multiple_select,
        "answer_max_length": ANSWER_MAX_LENGTH,
        "number": position + 1,
        "total": len(questions),
        "is_last": position + 1 == len(questions),
        "answered": answer is not None,
        "answer": answer,
        "selected_ids": answer if multiple_select and answer is not None else [answer],
        "answered_correctly": grade_answer(question, answer) is True,
    }
    return render(request, "quizzes/quiz_take.html", context)


@login_required
@require_POST
def quiz_next(request, pk):
    """Move on to the next question. Only an answered question can be left, so none can be skipped."""
    quiz = get_object_or_404(active_quizzes(request.user), pk=pk)
    progress = request.session.get(_progress_key(quiz.id))
    if progress is None:
        return redirect("quizzes:detail", pk=quiz.id)
    question_ids = list(quiz.questions.values_list("id", flat=True))
    position = progress["position"]
    if position < len(question_ids) and str(question_ids[position]) in progress["answers"]:
        progress["position"] = position + 1
        request.session.modified = True
        # Leaving the last question finishes the quiz. Position can't move past the end,
        # so a second click or a refresh never saves the same attempt twice.
        if progress["position"] == len(question_ids):
            answers = {int(question_id): answer for question_id, answer in progress["answers"].items()}
            record_attempt(request.user, quiz, answers)
    # quiz_take sends the user on to the result after the last question.
    return redirect("quizzes:take", pk=quiz.id)


@login_required
@require_GET
def quiz_result(request, pk):
    """The score screen at the end of a quiz."""
    quiz = get_object_or_404(active_quizzes(request.user), pk=pk)
    progress = request.session.get(_progress_key(quiz.id))
    if progress is None:
        return redirect("quizzes:detail", pk=quiz.id)
    total = quiz.questions.count()
    if progress["position"] < total:
        return redirect("quizzes:take", pk=quiz.id)
    answers = {int(question_id): answer for question_id, answer in progress["answers"].items()}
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
def quiz_request_retry(request, pk):
    try:
        name = retry_notebooklm_request(request.user, pk)
    except QuizRequestError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Quiz “{name}” was queued again for NotebookLM.")
    return redirect("quizzes:list")


@login_required
@require_POST
def quiz_request_delete(request, pk):
    """The Delete button in the Quiz table: moves the row to the Bin (after the confirmation pop-up)."""
    name = move_to_bin(request.user, pk)
    if name is None:
        raise Http404("Quiz not found.")
    messages.success(request, f"Quiz “{name}” was moved to the Bin.")
    return redirect("quizzes:list")


# ---------- Settings ----------

RECENT_RESULTS = 10


@login_required
@require_GET
def quiz_progress(request):
    """QEF Progress tab: the quiz part of PTM's stats. PTM owns and computes them; QEF only shows them."""
    summary = progress_services.get_summary(request.user)
    accuracy = summary["accuracy_percent"]
    average = progress_services.get_quiz_average(request.user)
    # (label, value, icon) for each tile, in display order. None shows as "—" (no data yet).
    tiles = [
        ("Quizzes", summary["quizzes_imported"], "fa-clipboard-question"),
        ("Questions in quizzes", summary["quiz_questions"], "fa-list-ol"),
        ("Quizzes completed", summary["quizzes_completed"], "fa-flag-checkered"),
        ("Questions answered", summary["questions_answered"], "fa-circle-question"),
        ("Right answers", summary["correct_answers"], "fa-check"),
        ("Wrong answers", summary["incorrect_answers"], "fa-xmark"),
        ("Accuracy", None if accuracy is None else f"{accuracy}%", "fa-bullseye"),
        ("Quiz average", None if average is None else f"{average}%", "fa-chart-simple"),
    ]
    context = {
        "tiles": tiles,
        "weak_topics": progress_services.get_weak_topics(request.user),
        "weak_below": progress_services.WEAK_TOPIC_PERCENT,
        "history": progress_services.get_quiz_history(request.user, limit=RECENT_RESULTS),
    }
    return render(request, "quizzes/quiz_progress.html", context)


@login_required
@require_GET
def qef_settings(request):
    """QEF Settings. Its only tab for now is the Bin."""
    return render(request, "quizzes/qef_settings.html", {"binned_requests": binned_requests(request.user)})


@login_required
@require_POST
def bin_restore(request, pk):
    name = restore_from_bin(request.user, pk)
    if name is None:
        raise Http404("Quiz not found in the Bin.")
    messages.success(request, f"Quiz “{name}” was restored.")
    return redirect("quizzes:settings")


@login_required
@require_POST
def bin_delete(request, pk):
    """Delete forever: the row, its quiz, results and files (after the confirmation pop-up)."""
    name = delete_quiz_request(request.user, pk)
    if name is None:
        raise Http404("Quiz not found in the Bin.")
    messages.success(request, f"Quiz “{name}” was deleted forever.")
    return redirect("quizzes:settings")
