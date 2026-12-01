from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from .forms import CreateQuizForm
from .models import QuizRequest
from .services import QuizRequestError, create_quiz_request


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
    quiz_requests = QuizRequest.objects.filter(user=request.user)
    context = {"form": form, "notes_tree": _notes_tree(form), "quiz_requests": quiz_requests, "open_create_modal": open_create_modal}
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
            messages.success(request, f"Quiz request “{quiz_request.name}” was created.")
            return redirect("quizzes:list")
    # Not redirecting here on purpose: re-rendering keeps what the user typed and shows the errors.
    return _render_quiz_list(request, form, open_create_modal=True)
