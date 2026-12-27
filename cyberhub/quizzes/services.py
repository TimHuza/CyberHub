"""Export Create Quiz requests for their generator and import finished quizzes.

Writes into CODEX_SOURCES_DIR:
  notes/<stamp>/<id>-<title>.md   the chosen NTT notes
  requests/<stamp>-quiz.json      the request that codex_watch picks up
  notebooklm_requests/<stamp>-quiz.json    the request that notebooklm_watch uses
Reads from CODEX_SOURCES_DIR:
  quizzes/<stamp>-quiz.json       the quiz Codex wrote (format: docs/codex/QUIZ_FORMAT.md)
"""
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from notes import services as notes_services
from progress import services as progress_services

from .models import Choice, Question, Quiz, QuizAttempt, QuizRequest

STAMP_FORMAT = "%Y-%m-%d-%H%M"
STAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}-\d{4}")
MAX_SLUG_LENGTH = 60
SAME_MINUTE_MESSAGE = "A quiz request was already created this minute. Please try again in a minute."

# Limits from docs/codex/QUIZ_FORMAT.md; keep the two in sync.
QUIZ_FILE_MAX_BYTES = 100 * 1024
DESCRIPTION_MAX_LENGTH = 300
QUESTION_MAX_LENGTH = 500
OPTION_MAX_LENGTH = 200
ANSWER_MAX_LENGTH = 200
MAX_ACCEPTED_ANSWERS = 5
EXPLANATION_MAX_LENGTH = 1000
OPTIONS_PER_QUESTION = 4
MAX_REPORTED_PROBLEMS = 10

QUIZ_FIELDS = {"description", "questions"}
QUESTION_FIELDS = {
    "multiple-choice": {"type", "question", "options", "explanation"},
    "multiple-select": {"type", "question", "options", "explanation"},
    "fill-in-the-blank": {"type", "question", "accepted_answers", "explanation"},
    "short-answer": {"type", "question", "accepted_answers", "explanation"},
    "true-or-false": {"type", "question", "answer", "explanation"},
}
OPTION_FIELDS = {"text", "correct"}

NOT_READY_MESSAGE = "The quiz file is not ready yet."
ALREADY_IMPORTED_MESSAGE = "This quiz has already been imported."


class QuizRequestError(Exception):
    """A problem the user should see; the message is safe to show them."""


class QuizImportError(Exception):
    """A problem importing a quiz file. The message and `problems` are safe to show the user."""

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or []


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


def question_types(quiz_request: QuizRequest) -> list[str]:
    """The question types this request allows, as written in the request and quiz JSON."""
    choices = ((quiz_request.allow_multiple_choice, Question.QuestionType.MULTIPLE_CHOICE),
               (quiz_request.allow_multiple_select, Question.QuestionType.MULTIPLE_SELECT),
               (quiz_request.allow_fill_in_the_blank, Question.QuestionType.FILL_IN_THE_BLANK),
               (quiz_request.allow_short_answer, Question.QuestionType.SHORT_ANSWER),
               (quiz_request.allow_true_false, Question.QuestionType.TRUE_OR_FALSE))
    return [question_type.value for allowed, question_type in choices if allowed]


def build_request_data(quiz_request: QuizRequest, note_paths: list[str]) -> dict:
    return {
        "name": quiz_request.name,
        "notes": note_paths,
        "allow-materials": quiz_request.allow_materials,
        "number-of-questions": quiz_request.number_of_questions,
        "difficulty": quiz_request.difficulty,
        "question-types": question_types(quiz_request),
        "output": f"quizzes/{quiz_request.stamp}-quiz.json",
    }


def request_manifest_path(quiz_request: QuizRequest) -> Path:
    folder = "notebooklm_requests" if quiz_request.notebooklm_notebook_id else "requests"
    return safe_path(folder, f"{quiz_request.stamp}-quiz.json")


def can_send_to_notebooklm(user) -> bool:
    user_id = settings.QEF_NOTEBOOKLM_USER_ID
    return bool(user_id and user.is_authenticated and user.pk is not None and str(user.pk) == user_id)


def create_quiz_request(
    user, *, name: str, folder_ids, note_ids, number_of_questions: int,
    allow_multiple_choice: bool, allow_materials: bool, difficulty: str = QuizRequest.Difficulty.MEDIUM,
    allow_multiple_select: bool = False, allow_fill_in_the_blank: bool = False,
    allow_short_answer: bool = False, allow_true_false: bool = False, send_to_notebooklm: bool = False,
) -> QuizRequest:
    """Save a QuizRequest and write its exports. Raises QuizRequestError on user-fixable problems."""
    notebook_id = ""
    profile = ""
    if send_to_notebooklm:
        if not can_send_to_notebooklm(user):
            raise QuizRequestError("NotebookLM generation is not available for this CyberHub account.")
        notebook_id = settings.QEF_NOTEBOOKLM_NOTEBOOK_ID
        profile = settings.QEF_NOTEBOOKLM_PROFILE
        if not notebook_id or not profile or len(notebook_id) > 128 or len(profile) > 128:
            raise QuizRequestError("NotebookLM needs a configured notebook ID and signed-in profile.")
        if not allow_multiple_choice or any((allow_multiple_select, allow_fill_in_the_blank, allow_short_answer, allow_true_false)):
            raise QuizRequestError("For NotebookLM, choose Multiple Choice as the only question type.")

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
            quiz_request = QuizRequest.objects.create(
                user=user, name=name, stamp=stamp, number_of_questions=number_of_questions, difficulty=difficulty,
                allow_multiple_choice=allow_multiple_choice, allow_multiple_select=allow_multiple_select,
                allow_fill_in_the_blank=allow_fill_in_the_blank, allow_short_answer=allow_short_answer,
                allow_true_false=allow_true_false, allow_materials=allow_materials,
                notebooklm_notebook_id=notebook_id, notebooklm_profile=profile,
            )
            note_paths = export_notes(notes, stamp)
            write_json_atomically(request_manifest_path(quiz_request), build_request_data(quiz_request, note_paths))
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


# ---------- Importing a quiz Codex wrote (quiz JSON is untrusted input) ----------

def quiz_file_path(quiz_request: QuizRequest) -> Path:
    return safe_path("quizzes", f"{quiz_request.stamp}-quiz.json")


def _has_quiz_file(quiz_request: QuizRequest) -> bool:
    try:
        return quiz_file_path(quiz_request).is_file()
    except QuizRequestError:
        # CODEX_SOURCES_DIR isn't set up, so no quiz file can be ready. The page should still load.
        return False


def active_requests(user):
    """The user's requests that aren't in the Bin."""
    return QuizRequest.objects.filter(user=user, deleted_at__isnull=True)


def active_quizzes(user):
    """The user's quizzes whose request isn't in the Bin. A quiz without a request counts as active
    (Django uses a LEFT JOIN here, so a missing request also gives a NULL deleted_at)."""
    return Quiz.objects.filter(user=user, request__deleted_at__isnull=True)


def mark_ready_requests(user) -> None:
    """Mark the user's waiting/generating requests as ready once Codex has written their quiz file.

    Called on every Quiz page load, so it works without the codex_watch watcher (e.g. quizzes made
    in a Codex chat). Running it twice changes nothing more: it only moves a status forward.
    """
    pending_statuses = [QuizRequest.Status.WAITING, QuizRequest.Status.GENERATING]
    pending = active_requests(user).filter(status__in=pending_statuses, notebooklm_notebook_id="")
    ready_ids = [quiz_request.id for quiz_request in pending if _has_quiz_file(quiz_request)]
    if ready_ids:
        # Filtering on status again means a request that changed in the meantime is left alone.
        # update() skips auto_now, so updated_at is set by hand.
        QuizRequest.objects.filter(id__in=ready_ids, status__in=pending_statuses).update(status=QuizRequest.Status.READY, updated_at=timezone.now())


def importable_requests(user):
    """The user's requests that can be imported now: ready or failed ones whose quiz file exists.

    Failed ones are included so a fixed or regenerated file can be imported without a new request.
    """
    candidates = active_requests(user).filter(status__in=[QuizRequest.Status.READY, QuizRequest.Status.FAILED])
    return QuizRequest.objects.filter(id__in=[quiz_request.id for quiz_request in candidates if _has_quiz_file(quiz_request)])


def read_quiz_file(path: Path):
    """Read and parse a quiz file. Raises QuizImportError if it is too big, not UTF-8 or not JSON."""
    try:
        with path.open("rb") as file:
            # Read one byte past the limit: then we know it's too big without loading a huge file.
            raw = file.read(QUIZ_FILE_MAX_BYTES + 1)
    except OSError:
        raise QuizImportError("Could not read the quiz file.")
    if len(raw) > QUIZ_FILE_MAX_BYTES:
        raise QuizImportError(f"The quiz file is larger than {QUIZ_FILE_MAX_BYTES // 1024} KB.")
    try:
        # utf-8-sig also accepts a file that starts with a BOM, which some Windows tools add.
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise QuizImportError("The quiz file is not UTF-8 text.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise QuizImportError(f"The quiz file is not valid JSON (line {error.lineno}, column {error.colno}).")
    except (ValueError, RecursionError):
        # JSON that Python still refuses: nesting thousands of levels deep, or a number with
        # thousands of digits. Without this, a hostile file would crash the page instead of failing.
        raise QuizImportError("The quiz file is not valid JSON.")


def _field_names(names) -> str:
    # Field names come from the untrusted file, so shorten them and keep only printable characters
    # before putting them in a message (no fake extra lines, nothing SQLite can't save).
    return ", ".join('"' + "".join(char for char in name[:40] if char.isprintable()) + '"' for name in sorted(names)[:5])


def _has_bad_characters(value: str) -> bool:
    """True for text SQLite can't save (lone surrogates) or with control characters other than line breaks and tabs."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return any(unicodedata.category(char) == "Cc" and char not in "\n\r\t" for char in value)


def _check_fields(problems: list[str], where: str, item: dict, expected: set[str]) -> None:
    missing = expected - item.keys()
    unknown = item.keys() - expected
    if missing:
        problems.append(f"{where}: missing field(s) {_field_names(missing)}.")
    if unknown:
        problems.append(f"{where}: unknown field(s) {_field_names(unknown)}.")


def _check_text(problems: list[str], where: str, field: str, value, max_length: int) -> None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f'{where}: "{field}" must be non-empty text.')
    elif _has_bad_characters(value):
        problems.append(f'{where}: "{field}" contains characters that are not allowed.')
    elif len(value.strip()) > max_length:
        problems.append(f'{where}: "{field}" must be at most {max_length} characters (found {len(value.strip())}).')


def _check_options(problems: list[str], where: str, options, *, multiple: bool) -> None:
    if not isinstance(options, list) or len(options) != OPTIONS_PER_QUESTION:
        problems.append(f'{where}: "options" must be a list of exactly {OPTIONS_PER_QUESTION} options.')
        return
    texts = []
    correct_count = 0
    for letter, option in zip("ABCD", options):
        label = f"{where}, option {letter}"
        if not isinstance(option, dict):
            problems.append(f"{label} must be a JSON object.")
            continue
        _check_fields(problems, label, option, OPTION_FIELDS)
        if "text" in option:
            _check_text(problems, label, "text", option["text"], OPTION_MAX_LENGTH)
            if isinstance(option["text"], str) and option["text"].strip():
                texts.append(option["text"].strip().casefold())
        if "correct" in option:
            # isinstance(1, bool) is False, so 1/0 and "true" are rejected; only JSON true/false pass.
            if not isinstance(option["correct"], bool):
                problems.append(f'{label}: "correct" must be true or false.')
            elif option["correct"]:
                correct_count += 1
    if multiple and correct_count not in (2, 3):
        problems.append(f"{where}: two or three options must be correct (found {correct_count}).")
    elif not multiple and correct_count != 1:
        problems.append(f"{where}: exactly one option must be correct (found {correct_count}).")
    if len(texts) != len(set(texts)):
        problems.append(f"{where}: two options have the same text.")


def _normalize_answer(text: str) -> str:
    return " ".join(text.split()).casefold()


def _check_accepted_answers(problems: list[str], where: str, answers) -> None:
    if not isinstance(answers, list) or not 1 <= len(answers) <= MAX_ACCEPTED_ANSWERS:
        problems.append(f'{where}: "accepted_answers" must be a list of 1 to {MAX_ACCEPTED_ANSWERS} answers.')
        return
    for index, answer in enumerate(answers, start=1):
        _check_text(problems, where, f"accepted_answers[{index}]", answer, ANSWER_MAX_LENGTH)
    normalized = [_normalize_answer(answer) for answer in answers if isinstance(answer, str)]
    if len(normalized) != len(set(normalized)):
        problems.append(f"{where}: two accepted answers have the same text.")


def _check_question(problems: list[str], where: str, question, allowed_types: list[str]) -> None:
    if not isinstance(question, dict):
        problems.append(f"{where} must be a JSON object.")
        return
    question_type = question.get("type")
    if not isinstance(question_type, str) or question_type not in QUESTION_FIELDS:
        problems.append(f'{where}: "type" must be one of {_field_names(QUESTION_FIELDS)}.')
        return
    if question_type not in allowed_types:
        problems.append(f'{where}: type "{question_type}" was not allowed in this request.')
    _check_fields(problems, where, question, QUESTION_FIELDS[question_type])
    if "question" in question:
        _check_text(problems, where, "question", question["question"], QUESTION_MAX_LENGTH)
        text = question["question"]
        if question_type == Question.QuestionType.FILL_IN_THE_BLANK and isinstance(text, str) and len(re.findall(r"_{3,}", text)) != 1:
            problems.append(f"{where}: fill-in-the-blank questions must contain one blank (___).")
    if "explanation" in question:
        _check_text(problems, where, "explanation", question["explanation"], EXPLANATION_MAX_LENGTH)
    if question_type == Question.QuestionType.TRUE_OR_FALSE:
        if "answer" in question and not isinstance(question["answer"], bool):
            problems.append(f'{where}: "answer" must be true or false (not text or a number).')
    elif "options" in question:
        _check_options(problems, where, question["options"], multiple=question_type == Question.QuestionType.MULTIPLE_SELECT)
    elif "accepted_answers" in question:
        _check_accepted_answers(problems, where, question["accepted_answers"])


def validate_quiz_data(data, quiz_request: QuizRequest) -> list[str]:
    """Check quiz data against QUIZ_FORMAT.md. Returns a list of problems; empty means valid."""
    if not isinstance(data, dict):
        return ['The quiz must be a JSON object with "description" and "questions".']
    problems = []
    _check_fields(problems, "Quiz", data, QUIZ_FIELDS)
    if "description" in data:
        _check_text(problems, "Quiz", "description", data["description"], DESCRIPTION_MAX_LENGTH)
    if "questions" in data:
        questions = data["questions"]
        if not isinstance(questions, list):
            problems.append('Quiz: "questions" must be a list.')
        else:
            if len(questions) != quiz_request.number_of_questions:
                problems.append(f"Quiz: expected {quiz_request.number_of_questions} questions, found {len(questions)}.")
            allowed_types = question_types(quiz_request)
            for number, question in enumerate(questions, start=1):
                if len(problems) >= MAX_REPORTED_PROBLEMS:
                    break
                _check_question(problems, f"Question {number}", question, allowed_types)
    return problems[:MAX_REPORTED_PROBLEMS]


def _convert_notebooklm_multiple_choice(item: object) -> dict | None:
    if not isinstance(item, dict) or item.get("type") != "multiple_choice":
        return None

    answer_options = item.get("answerOptions")
    if not isinstance(answer_options, list) or len(answer_options) != OPTIONS_PER_QUESTION:
        return None

    options = []
    explanation = None
    for option in answer_options:
        if not isinstance(option, dict) or not isinstance(option.get("isCorrect"), bool):
            return None
        correct = option["isCorrect"]
        options.append({"text": option.get("text"), "correct": correct})
        if correct:
            explanation = option.get("rationale")

    return {
        "type": Question.QuestionType.MULTIPLE_CHOICE.value,
        "question": item.get("question"),
        "options": options,
        "explanation": explanation,
    }


def convert_notebooklm_quiz(data: object, quiz_request: QuizRequest, *, description: str) -> dict:
    """Convert a Studio export into a quiz that passes QEF's import checks."""
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise QuizImportError("NotebookLM did not return a quiz with a question list.")

    allowed_types = question_types(quiz_request)
    if Question.QuestionType.MULTIPLE_CHOICE not in allowed_types:
        raise QuizImportError("NotebookLM conversion currently requires multiple choice to be selected.")

    requested_count = quiz_request.number_of_questions
    questions = []
    for item in data["questions"]:
        question = _convert_notebooklm_multiple_choice(item)
        if question is None:
            continue
        problems = []
        _check_question(problems, "NotebookLM question", question, allowed_types)
        if not problems:
            questions.append(question)
            if len(questions) == requested_count:
                break

    if len(questions) < requested_count:
        raise QuizImportError(
            f"NotebookLM returned {len(questions)} valid multiple-choice questions. "
            f"The quiz requires {requested_count}."
        )

    quiz = {"description": description, "questions": questions}
    problems = validate_quiz_data(quiz, quiz_request)
    if problems:
        raise QuizImportError("The converted NotebookLM quiz did not pass validation.", problems)
    if len(json.dumps(quiz, ensure_ascii=False).encode("utf-8")) > QUIZ_FILE_MAX_BYTES:
        raise QuizImportError(f"The converted NotebookLM quiz is larger than {QUIZ_FILE_MAX_BYTES // 1024} KB.")
    return quiz


def _build_choices(question: Question, item: dict) -> list[Choice]:
    if item["type"] == Question.QuestionType.TRUE_OR_FALSE:
        answers = [("True", item["answer"] is True), ("False", item["answer"] is False)]
    else:
        answers = [(option["text"].strip(), option["correct"]) for option in item["options"]]
    return [Choice(question=question, order=order, text=text, is_correct=correct) for order, (text, correct) in enumerate(answers, start=1)]


def _mark_failed(quiz_request: QuizRequest, problems: list[str]) -> None:
    quiz_request.status = QuizRequest.Status.FAILED
    quiz_request.error_message = "\n".join(problems)
    quiz_request.save(update_fields=["status", "error_message", "updated_at"])


def import_quiz(user, request_id: int) -> Quiz:
    """Validate the quiz file of one of the user's requests and save it as a Quiz. Raises QuizImportError."""
    quiz_request = active_requests(user).filter(id=request_id).first()
    if quiz_request is None:
        raise QuizImportError("Quiz request not found.")
    if quiz_request.status == QuizRequest.Status.IMPORTED:
        raise QuizImportError(ALREADY_IMPORTED_MESSAGE)
    # The service guards its own rule instead of trusting the form: Codex may still be writing
    # the file of a waiting/generating request.
    if quiz_request.status not in (QuizRequest.Status.READY, QuizRequest.Status.FAILED):
        raise QuizImportError(NOT_READY_MESSAGE)

    try:
        path = quiz_file_path(quiz_request)
    except QuizRequestError as error:
        raise QuizImportError(str(error))
    if not path.is_file():
        raise QuizImportError(NOT_READY_MESSAGE)

    # A bad file marks the request as failed, so the quiz list can show why.
    # It stays importable: once the file is fixed, the user can simply try again.
    try:
        data = read_quiz_file(path)
    except QuizImportError as error:
        problems = [str(error)]
    else:
        problems = validate_quiz_data(data, quiz_request)
    if problems:
        _mark_failed(quiz_request, problems)
        raise QuizImportError("The quiz file has problems.", problems)

    # One transaction: if anything fails halfway, no half-imported quiz is left behind.
    try:
        with transaction.atomic():
            quiz = Quiz.objects.create(user=user, request=quiz_request, name=quiz_request.name, description=data["description"].strip())
            for order, item in enumerate(data["questions"], start=1):
                question = Question.objects.create(
                    quiz=quiz, order=order, question_type=item["type"], text=item["question"].strip(),
                    explanation=item["explanation"].strip(), accepted_answers=[answer.strip() for answer in item.get("accepted_answers", [])],
                )
                if not question.expects_text:
                    Choice.objects.bulk_create(_build_choices(question, item))
            quiz_request.status = QuizRequest.Status.IMPORTED
            quiz_request.error_message = ""
            quiz_request.save(update_fields=["status", "error_message", "updated_at"])
            progress_services.record_event(user, "quiz_imported", "qef", data={"quiz_id": quiz.id, "topic": quiz.name, "questions": len(data["questions"])})
    except IntegrityError:
        # Quiz.request is one-to-one: a second import running at the same moment (double-click) lands here.
        # Any other integrity error is a real bug, so it is raised as-is instead of being hidden.
        if Quiz.objects.filter(request=quiz_request).exists():
            raise QuizImportError(ALREADY_IMPORTED_MESSAGE)
        raise
    return quiz


# ---------- Home ----------

def search_quizzes(user, query: str = ""):
    """The user's quizzes, pinned first (Quiz.Meta.ordering). A query matches the name or description."""
    quizzes = active_quizzes(user)
    query = query.strip()
    if query:
        quizzes = quizzes.filter(Q(name__icontains=query) | Q(description__icontains=query))
    return quizzes


# ---------- Taking a quiz ----------

def grade_answer(question: Question, answer: int | list[int] | str | None) -> bool | None:
    """Grade an answer, or return None if it is missing or invalid for this question."""
    if question.expects_text:
        if not isinstance(answer, str) or not answer.strip() or len(answer) > ANSWER_MAX_LENGTH or _has_bad_characters(answer):
            return None
        accepted = question.accepted_answers
        if not isinstance(accepted, list) or not accepted or not all(isinstance(text, str) and text.strip() for text in accepted):
            return None
        return _normalize_answer(answer) in {_normalize_answer(text) for text in accepted}

    choices = {choice.id: choice.is_correct for choice in question.choices.all()}
    if question.question_type == Question.QuestionType.MULTIPLE_SELECT:
        if not isinstance(answer, list) or not answer or not all(type(choice_id) is int for choice_id in answer):
            return None
        selected = set(answer)
        if len(selected) != len(answer) or not selected <= choices.keys():
            return None
        return selected == {choice_id for choice_id, correct in choices.items() if correct}
    return choices.get(answer) if type(answer) is int else None


def count_correct(quiz: Quiz, answers: dict[int, int | list[int] | str]) -> int:
    """Count correctly answered questions in this quiz."""
    questions = quiz.questions.prefetch_related("choices")
    return sum(grade_answer(question, answers[question.id]) is True for question in questions if question.id in answers)


def record_attempt(user, quiz: Quiz, answers: dict[int, int | list[int] | str]) -> QuizAttempt:
    """Save the score of a finished quiz and report it to PTM."""
    with transaction.atomic():
        attempt = QuizAttempt.objects.create(user=user, quiz=quiz, score=count_correct(quiz, answers), total=quiz.questions.count())
        progress_services.record_event(
            user, "quiz_completed", "qef",
            data={"attempt_id": attempt.id, "quiz_id": quiz.id, "topic": quiz.name, "total": attempt.total, "correct": attempt.score, "incorrect": attempt.total - attempt.score},
        )
    return attempt


# ---------- Pin and delete ----------

def toggle_pin(user, quiz_id: int) -> Quiz | None:
    """Pin or unpin one of the user's quizzes. Returns None if it isn't theirs (or doesn't exist)."""
    quiz = active_quizzes(user).filter(id=quiz_id).first()
    if quiz is None:
        return None
    quiz.is_pinned = not quiz.is_pinned
    quiz.save(update_fields=["is_pinned"])
    return quiz


def _delete_request_files(stamp: str) -> None:
    # A stamp the app made always looks like 2026-12-01-1530. Checking that first means an empty or odd
    # stamp can never turn "notes/<stamp>" into the whole notes/ folder.
    if not STAMP_PATTERN.fullmatch(stamp):
        return
    try:
        notes_folder = safe_path("notes", stamp)
        files = [safe_path(folder, f"{stamp}-quiz.json") for folder in ("requests", "notebooklm_requests", "quizzes")]
    except QuizRequestError:
        return  # CODEX_SOURCES_DIR not set up: there are no files to remove.
    shutil.rmtree(notes_folder, ignore_errors=True)
    for path in files:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # e.g. Codex has the file open; a leftover file does no harm.


def move_to_bin(user, request_id: int) -> str | None:
    """Move one of the user's requests (and its quiz) to the Bin. Returns the name, or None if it isn't theirs."""
    quiz_request = active_requests(user).filter(id=request_id).first()
    if quiz_request is None:
        return None
    quiz_request.deleted_at = timezone.now()
    quiz_request.save(update_fields=["deleted_at", "updated_at"])
    return quiz_request.name


def binned_requests(user):
    """The user's requests in the Bin, most recently deleted first."""
    return QuizRequest.objects.filter(user=user, deleted_at__isnull=False).order_by("-deleted_at")


def restore_from_bin(user, request_id: int) -> str | None:
    """Take one of the user's requests out of the Bin. Returns the name, or None if it isn't theirs or isn't binned."""
    quiz_request = binned_requests(user).filter(id=request_id).first()
    if quiz_request is None:
        return None
    quiz_request.deleted_at = None
    quiz_request.save(update_fields=["deleted_at", "updated_at"])
    return quiz_request.name


def delete_quiz_request(user, request_id: int) -> str | None:
    """Delete forever one of the user's binned requests, its quiz (with results) and its files.

    Returns the name, or None if it isn't theirs or isn't in the Bin: nothing can skip the Bin.
    """
    quiz_request = binned_requests(user).filter(id=request_id).first()
    if quiz_request is None:
        return None
    with transaction.atomic():
        # Quiz.request is SET_NULL (so cleaning up requests can't delete quizzes by accident),
        # so here, where the user asked to delete both, the quiz is deleted explicitly.
        Quiz.objects.filter(request=quiz_request).delete()
        quiz_request.delete()
    # Files last: if removing one fails, the database delete still stands and nothing is half-deleted.
    _delete_request_files(quiz_request.stamp)
    return quiz_request.name
