import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from notebooklm import AuthError, NotebookLMError
from notebooklm.types import QuizDifficulty, QuizQuantity, QuizQuestionType

from notes.models import Folder, Note
from quizzes.models import Quiz, QuizRequest
from quizzes.services import import_quiz, quiz_file_path, read_quiz_file, request_manifest_path, validate_quiz_data


class NotebookLMGenerationCommandTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(override_settings(CODEX_SOURCES_DIR=str(self.root)))
        self.user = get_user_model().objects.create_user(username="learner")
        self.request = QuizRequest.objects.create(
            user=self.user, name="Python containers", stamp="2026-12-26-1000",
            number_of_questions=10, difficulty=QuizRequest.Difficulty.HARD,
        )
        self.manifest = self.root / "requests" / f"{self.request.stamp}-quiz.json"
        self.manifest.parent.mkdir()
        self.notes = [f"notes/{self.request.stamp}/1-python.md", f"notes/{self.request.stamp}/2-tuples.md"]
        for path, title in zip(self.notes, ["Lists", "Tuples"]):
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"# {title}\n\nA study note.", encoding="utf-8")
        self._write_manifest(self.notes)

        self.storage_path = self.root / "mock-profile" / "storage_state.json"
        self.get_storage_path = self.enterContext(patch(
            "quizzes.notebooklm_generation.get_storage_path", return_value=self.storage_path,
        ))
        self.from_storage = self.enterContext(patch("quizzes.notebooklm_generation.NotebookLMClient.from_storage"))
        self.client = self.from_storage.return_value.__aenter__.return_value
        self.client.sources.add_text = AsyncMock(side_effect=[SimpleNamespace(id="source-a"), SimpleNamespace(id="source-b")])
        self.client.artifacts.generate_quiz = AsyncMock(return_value=SimpleNamespace(
            is_complete=False, is_failed=False, task_id="artifact-id",
        ))
        self.client.artifacts.wait_for_completion = AsyncMock(return_value=SimpleNamespace(is_complete=True))
        self.client.artifacts.download_quiz = AsyncMock(side_effect=self._write_export)
        self.export_count = 10

    def _write_manifest(self, notes):
        self.manifest.write_text(json.dumps({"notes": notes}), encoding="utf-8")

    def _write_export(self, notebook_id, output_path, *, artifact_id):
        questions = [
            {
                "type": "multiple_choice",
                "question": f"Which expression creates a tuple containing {number}?",
                "answerOptions": [
                    {"text": f"({number},)", "isCorrect": True, "rationale": "The comma creates a tuple."},
                    {"text": f"[{number}]", "isCorrect": False},
                    {"text": f"{{{number}}}", "isCorrect": False},
                    {"text": str(number), "isCorrect": False},
                ],
            }
            for number in range(self.export_count)
        ]
        Path(output_path).write_text(json.dumps({"questions": questions}), encoding="utf-8")

    def _run_command(self):
        output = StringIO()
        call_command("notebooklm_generate_quiz", self.request.pk, notebook="notebook-id", profile="study", stdout=output)
        return output.getvalue()

    def test_validated_quiz_is_ready_for_existing_upload_flow(self):
        self.assertIn("ready", self._run_command())

        self.get_storage_path.assert_called_once_with(profile="study")
        self.assertEqual(self.from_storage.call_args.kwargs["path"], str(self.storage_path))
        self.assertEqual(self.from_storage.call_args.kwargs["profile"], "study")
        self.assertEqual(self.client.sources.add_text.await_count, 2)
        self.client.sources.add_text.assert_any_await("notebook-id", "Lists", "# Lists\n\nA study note.", wait=True, wait_timeout=120)
        generation = self.client.artifacts.generate_quiz.await_args.kwargs
        self.assertEqual(generation["source_ids"], ["source-a", "source-b"])
        self.assertEqual(generation["difficulty"], QuizDifficulty.HARD)
        self.assertEqual(generation["quantity"], QuizQuantity.STANDARD)
        self.assertEqual(generation["question_types"], [QuizQuestionType.MULTIPLE_CHOICE])
        self.client.artifacts.wait_for_completion.assert_awaited_once_with("notebook-id", "artifact-id", timeout=300)
        self.assertEqual(self.client.artifacts.download_quiz.await_args.kwargs["artifact_id"], "artifact-id")

        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.READY)
        self.assertEqual(validate_quiz_data(read_quiz_file(quiz_file_path(self.request)), self.request), [])
        self.assertEqual(import_quiz(self.user, self.request.pk).questions.count(), 10)

    def test_incomplete_export_fails_without_publishing_quiz(self):
        self.export_count = 8
        with self.assertRaisesMessage(CommandError, "returned 8 valid multiple-choice questions"):
            self._run_command()

        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.FAILED)
        self.assertIn("requires 10", self.request.error_message)
        self.assertFalse(quiz_file_path(self.request).exists())

    def test_quiz_generation_failure_keeps_remote_error_details_private(self):
        self.client.artifacts.generate_quiz.side_effect = NotebookLMError("private remote response")
        with self.assertRaisesMessage(CommandError, "NotebookLM could not finish the quiz"):
            self._run_command()

        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.FAILED)
        self.assertNotIn("private remote response", self.request.error_message)
        self.assertFalse(quiz_file_path(self.request).exists())

    def test_invalid_profile_fails_and_request_can_be_retried(self):
        context = self.from_storage.return_value
        context.__aenter__.side_effect = ValueError("invalid profile")
        with self.assertRaisesMessage(CommandError, "Check its name and sign in again"):
            self._run_command()

        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.FAILED)
        self.client.sources.add_text.assert_not_awaited()

        context.__aenter__.side_effect = None
        self.assertIn("ready", self._run_command())

    def test_expired_sign_in_can_retry_the_same_request_through_qef(self):
        self.enterContext(override_settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)))
        self.request.notebooklm_notebook_id = "notebook-id"
        self.request.notebooklm_profile = "study"
        self.request.save(update_fields=["notebooklm_notebook_id", "notebooklm_profile"])
        self.manifest = request_manifest_path(self.request)
        self.manifest.parent.mkdir()
        self._write_manifest(self.notes)

        context = self.from_storage.return_value
        browser = Client()
        browser.force_login(self.user)
        retry_url = reverse("quizzes:retry", args=[self.request.pk])
        for error, guidance in (
            (AuthError("private remote response"), "Sign in to that profile again"),
            (ValueError("Authentication expired or invalid"), "Check its name and sign in again"),
        ):
            with self.subTest(error=type(error).__name__):
                context.__aenter__.side_effect = error
                call_command("notebooklm_watch", once=True, stdout=StringIO(), stderr=StringIO())
                self.request.refresh_from_db()
                self.assertEqual(self.request.status, QuizRequest.Status.FAILED)
                self.assertIn(guidance, self.request.error_message)
                self.assertNotIn(str(error), self.request.error_message)
                self.client.sources.add_text.assert_not_awaited()

                response = browser.post(retry_url, follow=True)
                self.assertContains(response, "was queued again for NotebookLM")
                self.request.refresh_from_db()
                self.assertEqual(self.request.status, QuizRequest.Status.WAITING)
                self.assertEqual(self.request.error_message, "")
                self.assertEqual(QuizRequest.objects.count(), 1)

        context.__aenter__.side_effect = None
        call_command("notebooklm_watch", once=True, stdout=StringIO())
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.READY)
        self.assertEqual(self.client.sources.add_text.await_count, 2)
        self.assertEqual(self.client.artifacts.generate_quiz.await_args.kwargs["source_ids"], ["source-a", "source-b"])

    def test_rejects_note_path_outside_request_before_contacting_notebooklm(self):
        self._write_manifest([self.notes[0], "notes/another-request/2-private.md"])
        with self.assertRaisesMessage(CommandError, "note path outside its Markdown exports"):
            self._run_command()

        self.from_storage.assert_not_called()
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.FAILED)

    def test_existing_result_is_never_overwritten(self):
        output = quiz_file_path(self.request)
        output.parent.mkdir()
        output.write_text("existing result", encoding="utf-8")
        with self.assertRaisesMessage(CommandError, "A quiz file already exists"):
            self._run_command()

        self.from_storage.assert_not_called()
        self.assertEqual(output.read_text(encoding="utf-8"), "existing result")

    def test_running_request_cannot_be_claimed_again(self):
        self.request.status = QuizRequest.Status.GENERATING
        self.request.save(update_fields=["status"])
        with self.assertRaisesMessage(CommandError, "already generating"):
            self._run_command()

        self.from_storage.assert_not_called()

    @override_settings(QEF_NOTEBOOKLM_NOTEBOOK_ID="notebook-id", QEF_NOTEBOOKLM_PROFILE="study")
    def test_create_quiz_queues_selected_notes_for_worker_and_upload(self):
        self.enterContext(override_settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)))
        folder = Folder.objects.create(user=self.user, name="Python")
        selected = Note.objects.create(user=self.user, folder=folder, title="Tuples", content="A study note.")
        Note.objects.create(user=self.user, folder=folder, title="Separate note", content="Do not send this.")
        browser_client = Client()
        browser_client.force_login(self.user)
        form_response = browser_client.get(reverse("quizzes:list"))
        # qef.js disables the submit button before the browser gathers the form values.
        self.assertContains(form_response, '<input type="hidden" name="generator" value="notebooklm">', html=True)
        self.assertNotContains(form_response, '<button type="submit" name="generator"')
        self.assertNotContains(form_response, "Prepare for Codex")
        response = browser_client.post(reverse("quizzes:create"), {
            "name": "Queued quiz", "note_ids": [selected.pk], "number_of_questions": 10,
            "difficulty": "hard", "generator": "notebooklm",
        }, follow=True)
        self.assertContains(response, "was queued for NotebookLM")
        self.assertContains(response, "Generating...")
        queued = QuizRequest.objects.get(name="Queued quiz", user=self.user)
        self.assertEqual(queued.status, QuizRequest.Status.WAITING)
        manifest = request_manifest_path(queued)
        self.assertEqual(manifest.parent.name, "notebooklm_requests")
        self.assertEqual(read_quiz_file(manifest)["notes"], [f"notes/{queued.stamp}/{selected.pk}-tuples.md"])
        self.assertFalse((self.root / "requests" / manifest.name).exists())
        self.from_storage.assert_not_called()

        with override_settings(QEF_NOTEBOOKLM_NOTEBOOK_ID="changed", QEF_NOTEBOOKLM_PROFILE="different"):
            call_command("notebooklm_watch", once=True, stdout=StringIO())
        self.get_storage_path.assert_called_once_with(profile="study")
        self.client.sources.add_text.assert_awaited_once_with(
            "notebook-id", "Tuples", "# Tuples\n\nA study note.", wait=True, wait_timeout=120,
        )
        queued.refresh_from_db()
        self.assertEqual(queued.status, QuizRequest.Status.READY)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.WAITING)

        response = browser_client.post(reverse("quizzes:upload"), {"quiz_request": queued.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Quiz.objects.get(request=queued).questions.count(), 10)

    def test_worker_does_not_pick_up_unselected_failed_or_binned_requests(self):
        for index, state in enumerate((QuizRequest.Status.FAILED, QuizRequest.Status.WAITING), start=1):
            QuizRequest.objects.create(
                user=self.user, name=f"Ignored quiz {index}", stamp=f"2026-12-26-100{index}",
                number_of_questions=10, notebooklm_notebook_id="notebook-id", notebooklm_profile="study",
                status=state, deleted_at=self.request.created_at if state == QuizRequest.Status.WAITING else None,
            )

        call_command("notebooklm_watch", once=True, stdout=StringIO())

        self.from_storage.assert_not_called()

    def test_worker_marks_preflight_failure_and_does_not_retry_it(self):
        self.request.notebooklm_notebook_id = "notebook-id"
        self.request.notebooklm_profile = "study"
        self.request.save(update_fields=["notebooklm_notebook_id", "notebooklm_profile"])
        with override_settings(CODEX_SOURCES_DIR=""):
            errors = StringIO()
            call_command("notebooklm_watch", once=True, stdout=StringIO(), stderr=errors)
            self.assertIn("CODEX_SOURCES_DIR is empty", errors.getvalue())
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, QuizRequest.Status.FAILED)

        errors = StringIO()
        call_command("notebooklm_watch", once=True, stdout=StringIO(), stderr=errors)
        self.assertEqual(errors.getvalue(), "")
        self.from_storage.assert_not_called()
