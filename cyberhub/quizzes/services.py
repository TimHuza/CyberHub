"""QEF engine: turns the Create Quiz choices into files Codex works on.

Writes into CODEX_SOURCES_DIR:
  notes/<stamp>/<id>-<title>.md   the chosen NTT notes
  requests/<stamp>-quiz.json      the request that codex_watch picks up
"""
import json
import os
import shutil
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify

from notes import services as notes_services

from .models import QuizRequest

STAMP_FORMAT = "%Y-%m-%d-%H%M"
MAX_SLUG_LENGTH = 60
SAME_MINUTE_MESSAGE = "A quiz request was already created this minute. Please try again in a minute."


class QuizRequestError(Exception):
    """A problem the user should see; the message is safe to show them."""


def sources_dir() -> Path:
    if not settings.CODEX_SOURCES_DIR:
        raise QuizRequestError("Quiz generation is not set up: CODEX_SOURCES_DIR is empty.")
    path = Path(settings.CODEX_SOURCES_DIR)
    # A relative path would depend on where the server was started (maybe inside the repo,
    # where Codex could see the code), and a typo would silently create a new folder tree.
    if not path.is_absolute() or not path.is_dir():
        raise QuizRequestError("Quiz generation is not set up: CODEX_SOURCES_DIR must be the full path of an existing folder.")
    return path.resolve()


def safe_path(*parts: str) -> Path:
    """Join parts under CODEX_SOURCES_DIR and refuse any result that escapes it."""
    base = sources_dir()
    path = base.joinpath(*parts).resolve()
    if not path.is_relative_to(base):
        raise QuizRequestError("Refused a file path outside CODEX_SOURCES_DIR.")
    return path


def note_filename(note) -> str:
    # slugify drops slashes, dots and other unsafe characters; the ID keeps names unique.
    # Cut to 60 characters so long titles can't push the path past Windows' 260-character limit.
    slug = slugify(note.title)[:MAX_SLUG_LENGTH].rstrip("-")
    return f"{note.id}-{slug or 'note'}.md"


def export_notes(notes, stamp: str) -> list[str]:
    """Write each note into notes/<stamp>/ and return their paths relative to CODEX_SOURCES_DIR."""
    folder = safe_path("notes", stamp)
    folder.mkdir(parents=True)  # fails if it already exists, so we never mix two requests
    relative_paths = []
    for note in notes:
        filename = note_filename(note)
        safe_path("notes", stamp, filename).write_text(f"# {note.title}\n\n{note.content}", encoding="utf-8")
        relative_paths.append(f"notes/{stamp}/{filename}")
    return relative_paths


def write_json_atomically(path: Path, data: dict) -> None:
    # Write to .tmp, then rename: the watcher only looks for .json, so it never sees half a file.
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def build_request_data(quiz_request: QuizRequest, note_paths: list[str]) -> dict:
    question_types = []
    if quiz_request.allow_multiple_choice:
        question_types.append("multiple-choice")
    if quiz_request.allow_true_false:
        question_types.append("true-or-false")
    return {
        "name": quiz_request.name,
        "notes": note_paths,
        "allow-materials": quiz_request.allow_materials,
        "number-of-questions": quiz_request.number_of_questions,
        "question-types": question_types,
        "output": f"quizzes/{quiz_request.stamp}-quiz.json",
    }


def create_quiz_request(user, *, name: str, folder_ids, note_ids, number_of_questions: int, allow_multiple_choice: bool, allow_true_false: bool, allow_materials: bool) -> QuizRequest:
    """Save a QuizRequest and write its files for Codex. Raises QuizRequestError on user-fixable problems."""
    notes = list(notes_services.get_notes(user, folder_ids=folder_ids, note_ids=note_ids))
    if not notes:
        raise QuizRequestError("Choose at least one note, or a folder that contains notes.")

    stamp = timezone.localtime().strftime(STAMP_FORMAT)
    if QuizRequest.objects.filter(stamp=stamp).exists() or safe_path("notes", stamp).exists():
        raise QuizRequestError(SAME_MINUTE_MESSAGE)

    # The check above can still lose a race (e.g. a double-click sends two POSTs at once),
    # so the two "someone else got this stamp first" errors below are handled too.
    try:
        with transaction.atomic():
            quiz_request = QuizRequest.objects.create(user=user, name=name, stamp=stamp, number_of_questions=number_of_questions, allow_multiple_choice=allow_multiple_choice, allow_true_false=allow_true_false, allow_materials=allow_materials)
            note_paths = export_notes(notes, stamp)
            write_json_atomically(safe_path("requests", f"{stamp}-quiz.json"), build_request_data(quiz_request, note_paths))
    except IntegrityError:
        # The unique stamp rule: another request saved this stamp between our check and our insert.
        raise QuizRequestError(SAME_MINUTE_MESSAGE)
    except FileExistsError:
        # notes/<stamp>/ belongs to another request, so it must NOT be deleted below.
        # (FileExistsError is a kind of OSError, so this has to come before the OSError branch.)
        raise QuizRequestError(SAME_MINUTE_MESSAGE)
    except OSError:
        # The database row was rolled back; remove the notes we already exported.
        shutil.rmtree(safe_path("notes", stamp), ignore_errors=True)
        raise QuizRequestError("Could not write the request files to CODEX_SOURCES_DIR.")
    return quiz_request
