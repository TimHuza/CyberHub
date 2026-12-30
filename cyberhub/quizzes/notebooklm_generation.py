import asyncio
import json
import os
import re
from contextlib import AsyncExitStack
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from django.db import transaction
from django.utils import timezone
from notebooklm import AuthError, NotebookLMClient, NotebookLMError
from notebooklm.options import ClientConfig, WebBackendConfig
from notebooklm.paths import get_storage_path
from notebooklm.types import QuizDifficulty, QuizQuantity, QuizQuestionType

from .models import Question, QuizRequest
from .services import (
    STAMP_PATTERN,
    QuizImportError,
    QuizRequestError,
    convert_notebooklm_quiz,
    question_types,
    quiz_file_path,
    read_quiz_file,
    request_manifest_path,
    safe_path,
    sources_dir,
)


def _exported_notes(request: QuizRequest) -> list[tuple[str, str]]:
    manifest = read_quiz_file(request_manifest_path(request))
    note_paths = manifest.get("notes") if isinstance(manifest, dict) else None
    if not isinstance(note_paths, list) or not note_paths:
        raise QuizRequestError("This request has no exported notes to send to NotebookLM.")

    notes = []
    note_folder = sources_dir() / "notes" / request.stamp
    for entry in note_paths:
        relative = PurePosixPath(entry) if isinstance(entry, str) else PurePosixPath()
        if (
            relative.parent != PurePosixPath("notes", request.stamp)
            or not re.fullmatch(r"[0-9]+-[a-z0-9_-]+\.md", relative.name)
        ):
            raise QuizRequestError("The request contains a note path outside its Markdown exports.")
        path = safe_path(*relative.parts)
        if path != note_folder / relative.name:
            raise QuizRequestError("The request contains a redirected note path.")
        content = path.read_text(encoding="utf-8")
        title = content.partition("\n")[0].removeprefix("# ").strip() or path.stem
        notes.append((title, content))
    return notes


async def _download_quiz(
    request: QuizRequest, notebook_id: str, profile: str, notes: list[tuple[str, str]], output: Path,
) -> None:
    quantity = QuizQuantity.STANDARD if request.number_of_questions <= 10 else QuizQuantity.MORE
    config = ClientConfig(backend=WebBackendConfig())
    async with AsyncExitStack() as stack:
        try:
            # An explicit storage path keeps inline environment auth from taking precedence over the chosen profile.
            storage_path = get_storage_path(profile=profile)
            client = await stack.enter_async_context(
                NotebookLMClient.from_storage(path=str(storage_path), profile=profile, config=config),
            )
        except (ValueError, FileNotFoundError):
            raise QuizRequestError("NotebookLM could not load the selected profile. Check its name and sign in again.") from None

        source_ids = []
        for title, content in notes:
            source = await client.sources.add_text(notebook_id, title, content, wait=True, wait_timeout=120)
            if not source.id:
                raise QuizRequestError("NotebookLM did not return an ID for an uploaded source.")
            source_ids.append(source.id)

        task = await client.artifacts.generate_quiz(
            notebook_id,
            source_ids=source_ids,
            instructions=(
                f"Write exactly {request.number_of_questions} distinct questions from the selected sources. "
                "Give each question four distinct choices, one correct answer, and a rationale for that answer."
            ),
            quantity=quantity,
            difficulty=QuizDifficulty[request.difficulty.upper()],
            question_types=[QuizQuestionType.MULTIPLE_CHOICE],
            include_images=False,
        )
        if task.is_failed or not task.task_id:
            raise QuizRequestError("NotebookLM did not start quiz generation.")
        artifact_id = task.task_id
        if not task.is_complete:
            task = await client.artifacts.wait_for_completion(notebook_id, artifact_id, timeout=300)
        if not task.is_complete:
            raise QuizRequestError("NotebookLM did not finish generating the quiz.")
        await client.artifacts.download_quiz(notebook_id, str(output), artifact_id=artifact_id)


def generate_notebooklm_quiz(request_id: int, *, notebook_id: str, profile: str, retry_failed: bool = True) -> None:
    """Run one explicitly selected request and publish its validated result for Upload Quiz."""
    active = QuizRequest.objects.filter(pk=request_id, deleted_at__isnull=True)
    request = active.first()
    if request is None:
        raise QuizRequestError("No active quiz request has that ID.")
    if request.notebooklm_notebook_id and (
        notebook_id != request.notebooklm_notebook_id or profile != request.notebooklm_profile
    ):
        raise QuizRequestError("Use the NotebookLM notebook and profile saved with this request.")
    if not STAMP_PATTERN.fullmatch(request.stamp):
        raise QuizRequestError("The quiz request has an invalid export stamp.")
    if question_types(request) != [Question.QuestionType.MULTIPLE_CHOICE]:
        raise QuizRequestError("This NotebookLM command supports requests for multiple choice only.")

    output = quiz_file_path(request)
    if output != sources_dir() / "quizzes" / f"{request.stamp}-quiz.json":
        raise QuizRequestError("The request's quiz output path is redirected.")
    if output.exists():
        raise QuizRequestError("A quiz file already exists for this request. Use Upload Quiz.")

    status = QuizRequest.Status
    allowed_statuses = [status.WAITING, status.FAILED] if retry_failed else [status.WAITING]
    eligible = active.filter(status__in=allowed_statuses)
    if not eligible.update(status=status.GENERATING, error_message="", updated_at=timezone.now()):
        raise QuizRequestError("This quiz request is already generating or has been completed.")

    generating = QuizRequest.objects.filter(pk=request_id, status=status.GENERATING)
    try:
        notes = _exported_notes(request)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="notebooklm-", dir=output.parent) as workspace:
            workspace = Path(workspace)
            raw_path = workspace / "studio.json"
            asyncio.run(_download_quiz(request, notebook_id, profile, notes, raw_path))
            quiz = convert_notebooklm_quiz(
                read_quiz_file(raw_path), request, description=f"Practice quiz for {request.name}.",
            )
            staged_path = workspace / "quiz.json"
            staged_path.write_bytes(json.dumps(quiz, ensure_ascii=False).encode("utf-8"))
            with transaction.atomic():
                if not generating.filter(deleted_at__isnull=True).update(status=status.READY, updated_at=timezone.now()):
                    raise QuizRequestError("The request changed during generation. The quiz was not published.")
                # Linking publishes the finished file in one step and refuses an existing result.
                os.link(staged_path, output)
    except (QuizImportError, QuizRequestError, NotebookLMError, OSError, UnicodeError, KeyboardInterrupt) as error:
        if isinstance(error, (QuizImportError, QuizRequestError)):
            message = str(error)
        elif isinstance(error, AuthError):
            message = "Google rejected the saved NotebookLM sign-in. Sign in to that profile again before retrying."
        elif isinstance(error, NotebookLMError):
            message = "NotebookLM could not finish the quiz. Check the signed-in profile and notebook access."
        elif isinstance(error, FileExistsError):
            message = "Another quiz file was written for this request. Use Upload Quiz."
        elif isinstance(error, KeyboardInterrupt):
            message = "NotebookLM quiz generation was interrupted."
        else:
            message = "Could not read the exported notes or write the quiz result."
        generating.update(status=status.FAILED, error_message=message, updated_at=timezone.now())
        if isinstance(error, KeyboardInterrupt):
            raise
        raise QuizRequestError(message) from None
    except Exception:
        generating.update(
            status=status.FAILED,
            error_message="Quiz generation stopped unexpectedly. Check the command output before retrying.",
            updated_at=timezone.now(),
        )
        raise
