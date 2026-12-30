import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone

# Test setup only: app code reads notes through notes.services, never these models.
from notes.models import Folder, Note
from quizzes import services
from quizzes.models import Question, Quiz, QuizRequest
from quizzes.services import QuizRequestError, create_quiz_request, safe_path

User = get_user_model()

FIXED_TIME = datetime(2026, 11, 30, 14, 15)
STAMP = "2026-11-30-1415"


class CreateQuizRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.folder = Folder.objects.create(user=cls.user, name="OSINT")
        cls.note = Note.objects.create(user=cls.user, folder=cls.folder, title="Tools", content="Shodan searches devices.")
        cls.other_folder = Folder.objects.create(user=cls.other_user, name="Secret")
        cls.other_note = Note.objects.create(user=cls.other_user, folder=cls.other_folder, title="Private", content="Not yours.")

    def setUp(self):
        # Each test gets its own empty CODEX_SOURCES_DIR and a fixed clock.
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.sources = Path(temp_dir.name).resolve()
        settings_override = override_settings(
            CODEX_SOURCES_DIR=str(self.sources), QEF_NOTEBOOKLM_USER_ID=str(self.user.pk),
            QEF_NOTEBOOKLM_NOTEBOOK_ID="notebook-id", QEF_NOTEBOOKLM_PROFILE="study",
        )
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        clock = mock.patch("quizzes.services.timezone.localtime", return_value=FIXED_TIME)
        clock.start()
        self.addCleanup(clock.stop)

    def create(self, **fields):
        values = {"name": "OSINT basics", "folder_ids": [], "note_ids": [self.note.id], "number_of_questions": 10}
        values.update(fields)
        return create_quiz_request(self.user, **values)

    def test_creates_request_exports_notes_and_writes_json(self):
        quiz_request = self.create(note_ids=[], folder_ids=[self.folder.id], difficulty="hard")

        self.assertEqual(quiz_request.stamp, STAMP)
        quiz_request.refresh_from_db()
        self.assertEqual(quiz_request.difficulty, "hard")
        self.assertEqual(QuizRequest.objects.count(), 1)
        note_path = f"notes/{STAMP}/{self.note.id}-tools.md"
        self.assertEqual((self.sources / note_path).read_text(encoding="utf-8"), "# Tools\n\nShodan searches devices.")
        manifest = self.sources / "notebooklm_requests" / f"{STAMP}-quiz.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(data, {"name": "OSINT basics", "notes": [note_path], "allow-materials": False, "number-of-questions": 10, "difficulty": "hard", "question-types": ["multiple-choice"], "output": f"quizzes/{STAMP}-quiz.json"})
        self.assertEqual(quiz_request.notebooklm_notebook_id, "notebook-id")
        self.assertEqual(quiz_request.notebooklm_profile, "study")
        self.assertFalse((self.sources / "requests").exists())
        self.assertFalse(list(manifest.parent.glob("*.tmp")))

    def test_dangerous_note_title_stays_inside_notes_folder(self):
        evil = Note.objects.create(user=self.user, folder=self.folder, title="../../evil", content="x")
        self.create(note_ids=[evil.id])

        exported = list((self.sources / "notes" / STAMP).iterdir())
        self.assertEqual([path.name for path in exported], [f"{evil.id}-evil.md"])
        self.assertFalse((self.sources.parent / "evil.md").exists())

    def test_missing_notebook_does_not_create_a_request_or_export_notes(self):
        with override_settings(QEF_NOTEBOOKLM_NOTEBOOK_ID=""), self.assertRaisesMessage(QuizRequestError, "configured notebook ID"):
            self.create()
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse(any(self.sources.iterdir()))

    def test_safe_path_refuses_path_outside_sources(self):
        with self.assertRaises(QuizRequestError):
            safe_path("..", "outside")

    def test_no_notes_chosen_is_refused(self):
        with self.assertRaises(QuizRequestError):
            self.create(note_ids=[], folder_ids=[])
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse(any(self.sources.iterdir()))

    def test_other_users_notes_are_refused(self):
        with self.assertRaises(QuizRequestError):
            self.create(note_ids=[self.other_note.id], folder_ids=[self.other_folder.id])
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse(any(self.sources.iterdir()))

    def test_empty_sources_dir_setting_is_refused(self):
        with override_settings(CODEX_SOURCES_DIR=""), self.assertRaises(QuizRequestError):
            self.create()

    def test_second_request_in_same_minute_is_refused(self):
        first = self.create()
        request_file = self.sources / "notebooklm_requests" / f"{STAMP}-quiz.json"
        original = request_file.read_text(encoding="utf-8")

        with self.assertRaises(QuizRequestError):
            self.create(name="Another quiz")
        self.assertEqual(list(QuizRequest.objects.all()), [first])
        self.assertEqual(request_file.read_text(encoding="utf-8"), original)

    def test_lost_race_on_database_stamp_is_a_friendly_error(self):
        # Simulates a double-click: the "exists?" check passed, then the unique stamp rule fails.
        with mock.patch.object(services.QuizRequest.objects, "create", side_effect=IntegrityError), self.assertRaises(QuizRequestError) as caught:
            self.create()
        self.assertIn("already created this minute", str(caught.exception))

    def test_lost_race_on_notes_folder_keeps_the_other_requests_files(self):
        # Another request created notes/<stamp>/ after our "exists?" check.
        other_files = self.sources / "notes" / STAMP
        with mock.patch.object(services.Path, "exists", return_value=False):
            other_files.mkdir(parents=True)
            (other_files / "theirs.md").write_text("keep me", encoding="utf-8")
            with self.assertRaises(QuizRequestError):
                self.create()
        self.assertEqual((other_files / "theirs.md").read_text(encoding="utf-8"), "keep me")
        self.assertFalse(QuizRequest.objects.exists())

    def test_relative_sources_dir_is_refused(self):
        with override_settings(CODEX_SOURCES_DIR="sources"), self.assertRaises(QuizRequestError):
            self.create()

    def test_missing_sources_dir_is_refused_and_not_created(self):
        missing = self.sources / "typo"
        with override_settings(CODEX_SOURCES_DIR=str(missing)), self.assertRaises(QuizRequestError):
            self.create()
        self.assertFalse(missing.exists())

    def test_long_note_title_gives_short_filename(self):
        long_note = Note.objects.create(user=self.user, folder=self.folder, title="word " * 40, content="x")
        self.create(note_ids=[long_note.id])
        [exported] = (self.sources / "notes" / STAMP).iterdir()
        slug = exported.name.removeprefix(f"{long_note.id}-").removesuffix(".md")
        self.assertLessEqual(len(slug), services.MAX_SLUG_LENGTH)
        self.assertFalse(slug.endswith("-"))
        # The full title is still inside the file.
        self.assertTrue(exported.read_text(encoding="utf-8").startswith(f"# {long_note.title}"))

    def test_write_failure_rolls_back_everything(self):
        with mock.patch.object(services, "write_json_atomically", side_effect=OSError("disk full")), self.assertRaises(QuizRequestError):
            self.create()
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse((self.sources / "notes" / STAMP).exists())


class ReadyRequestTests(TestCase):
    """mark_ready_requests and importable_requests: "ready" means Codex's quiz file exists."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.sources = Path(temp_dir.name).resolve()
        settings_override = override_settings(CODEX_SOURCES_DIR=str(self.sources))
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def make_request(self, stamp, status=QuizRequest.Status.WAITING, user=None, with_file=True):
        quiz_request = QuizRequest.objects.create(user=user or self.user, name=f"Quiz {stamp}", stamp=stamp, number_of_questions=10, status=status)
        if with_file:
            path = self.sources / "quizzes" / f"{stamp}-quiz.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text("{}", encoding="utf-8")
        return quiz_request

    def status_of(self, quiz_request):
        quiz_request.refresh_from_db()
        return quiz_request.status

    def test_marks_waiting_and_generating_requests_with_a_file_as_ready(self):
        waiting = self.make_request("2026-12-01-1000")
        generating = self.make_request("2026-12-01-1001", status=QuizRequest.Status.GENERATING)
        no_file = self.make_request("2026-12-01-1002", with_file=False)

        services.mark_ready_requests(self.user)

        self.assertEqual(self.status_of(waiting), QuizRequest.Status.READY)
        self.assertEqual(self.status_of(generating), QuizRequest.Status.READY)
        self.assertEqual(self.status_of(no_file), QuizRequest.Status.WAITING)

    def test_leaves_imported_failed_and_other_users_requests_alone(self):
        imported = self.make_request("2026-12-01-1000", status=QuizRequest.Status.IMPORTED)
        failed = self.make_request("2026-12-01-1001", status=QuizRequest.Status.FAILED)
        theirs = self.make_request("2026-12-01-1002", user=self.other_user)

        services.mark_ready_requests(self.user)

        self.assertEqual(self.status_of(imported), QuizRequest.Status.IMPORTED)
        self.assertEqual(self.status_of(failed), QuizRequest.Status.FAILED)
        self.assertEqual(self.status_of(theirs), QuizRequest.Status.WAITING)

    def test_does_nothing_when_sources_dir_is_not_set_up(self):
        waiting = self.make_request("2026-12-01-1000")
        with override_settings(CODEX_SOURCES_DIR=""):
            services.mark_ready_requests(self.user)
            self.assertEqual(list(services.importable_requests(self.user)), [])
        self.assertEqual(self.status_of(waiting), QuizRequest.Status.WAITING)

    def test_importable_are_own_ready_or_failed_requests_with_a_file(self):
        ready = self.make_request("2026-12-01-1000", status=QuizRequest.Status.READY)
        failed = self.make_request("2026-12-01-1001", status=QuizRequest.Status.FAILED)
        self.make_request("2026-12-01-1002", status=QuizRequest.Status.READY, with_file=False)
        self.make_request("2026-12-01-1003", status=QuizRequest.Status.FAILED, with_file=False)
        self.make_request("2026-12-01-1004", status=QuizRequest.Status.IMPORTED)
        self.make_request("2026-12-01-1005", status=QuizRequest.Status.WAITING)
        self.make_request("2026-12-01-1006", status=QuizRequest.Status.READY, user=self.other_user)

        self.assertEqual(set(services.importable_requests(self.user)), {ready, failed})


class PinAndDeleteTests(TestCase):
    STAMP = "2026-12-01-1000"

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.sources = Path(temp_dir.name).resolve()
        settings_override = override_settings(CODEX_SOURCES_DIR=str(self.sources))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.quiz_request = self.make_request_with_files(self.STAMP)
        self.quiz = Quiz.objects.create(user=self.user, request=self.quiz_request, name="OSINT basics")
        Question.objects.create(quiz=self.quiz, order=1, question_type="true-or-false", text="Q?", explanation="E.")

    def make_request_with_files(self, stamp, user=None):
        for relative in [f"notes/{stamp}/1-tools.md", f"requests/{stamp}-quiz.json", f"quizzes/{stamp}-quiz.json"]:
            path = self.sources / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
        return QuizRequest.objects.create(user=user or self.user, name="OSINT basics", stamp=stamp, number_of_questions=10, status=QuizRequest.Status.IMPORTED)

    def files_of(self, stamp):
        return [self.sources / "notes" / stamp, self.sources / "requests" / f"{stamp}-quiz.json", self.sources / "quizzes" / f"{stamp}-quiz.json"]

    # --- Pin ---

    def test_toggle_pin_flips_is_pinned(self):
        self.assertTrue(services.toggle_pin(self.user, self.quiz.id).is_pinned)
        self.assertFalse(services.toggle_pin(self.user, self.quiz.id).is_pinned)

    def test_other_user_cannot_pin(self):
        self.assertIsNone(services.toggle_pin(self.other_user, self.quiz.id))
        self.quiz.refresh_from_db()
        self.assertFalse(self.quiz.is_pinned)

    # --- Delete ---

    def test_delete_removes_request_quiz_questions_and_files(self):
        services.move_to_bin(self.user, self.quiz_request.id)
        self.assertEqual(services.delete_quiz_request(self.user, self.quiz_request.id), "OSINT basics")
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse(Quiz.objects.exists())
        self.assertFalse(Question.objects.exists())
        for path in self.files_of(self.STAMP):
            self.assertFalse(path.exists(), path)

    def test_delete_keeps_other_requests_files(self):
        other_stamp = "2026-12-01-1001"
        self.make_request_with_files(other_stamp)
        services.move_to_bin(self.user, self.quiz_request.id)
        services.delete_quiz_request(self.user, self.quiz_request.id)
        for path in self.files_of(other_stamp):
            self.assertTrue(path.exists(), path)

    def test_other_user_cannot_delete(self):
        services.move_to_bin(self.user, self.quiz_request.id)
        self.assertIsNone(services.delete_quiz_request(self.other_user, self.quiz_request.id))
        self.assertTrue(QuizRequest.objects.filter(id=self.quiz_request.id).exists())
        for path in self.files_of(self.STAMP):
            self.assertTrue(path.exists(), path)

    def test_delete_works_when_files_are_already_gone(self):
        shutil.rmtree(self.sources / "notes")
        services.move_to_bin(self.user, self.quiz_request.id)
        services.delete_quiz_request(self.user, self.quiz_request.id)
        self.assertFalse(QuizRequest.objects.exists())

    def test_odd_stamp_never_removes_the_whole_notes_folder(self):
        # Can't happen with app-made stamps; this proves the safety check if it ever did.
        odd = QuizRequest.objects.create(user=self.user, name="Odd", stamp="", number_of_questions=10, deleted_at=timezone.now())
        services.delete_quiz_request(self.user, odd.id)
        self.assertTrue((self.sources / "notes" / self.STAMP).exists())
