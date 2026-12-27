import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

# Test setup only: app code reads notes through notes.services, never these models.
from notes.models import Folder, Note
from quizzes.forms import CreateQuizForm, UploadQuizForm
from quizzes.models import QuizRequest

User = get_user_model()


class UploadQuizFormTests(TestCase):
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
        (self.sources / "quizzes").mkdir()

    def make_request(self, stamp, user, status):
        (self.sources / "quizzes" / f"{stamp}-quiz.json").write_text("{}", encoding="utf-8")
        return QuizRequest.objects.create(user=user, name="Quiz", stamp=stamp, number_of_questions=10, status=status)

    def test_own_ready_request_is_accepted(self):
        ready = self.make_request("2026-12-01-1000", self.user, QuizRequest.Status.READY)
        form = UploadQuizForm({"quiz_request": str(ready.id)}, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["quiz_request"], ready)

    def test_other_users_request_is_rejected(self):
        theirs = self.make_request("2026-12-01-1000", self.other_user, QuizRequest.Status.READY)
        form = UploadQuizForm({"quiz_request": str(theirs.id)}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("not ready to import", form.errors["quiz_request"][0])

    def test_request_that_is_not_ready_is_rejected(self):
        waiting = self.make_request("2026-12-01-1000", self.user, QuizRequest.Status.WAITING)
        imported = self.make_request("2026-12-01-1001", self.user, QuizRequest.Status.IMPORTED)
        for quiz_request in [waiting, imported]:
            with self.subTest(status=quiz_request.status):
                self.assertFalse(UploadQuizForm({"quiz_request": str(quiz_request.id)}, user=self.user).is_valid())

    def test_nothing_chosen_is_rejected(self):
        form = UploadQuizForm({}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("Choose a quiz to import.", form.errors["quiz_request"])


class CreateQuizFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.folder = Folder.objects.create(user=cls.user, name="OSINT")
        cls.note = Note.objects.create(user=cls.user, folder=cls.folder, title="Tools", content="Shodan searches devices.")
        cls.other_folder = Folder.objects.create(user=cls.other_user, name="Secret")
        cls.other_note = Note.objects.create(user=cls.other_user, folder=cls.other_folder, title="Private", content="Not yours.")

    def make_form(self, **changes):
        """A valid submission, with any field replaced by the test's changes."""
        data = {"name": "OSINT basics", "folder_ids": [str(self.folder.id)], "note_ids": [], "number_of_questions": "10", "difficulty": "medium", "allow_multiple_choice": "on"}
        data.update(changes)
        # A browser sends nothing at all for an unticked checkbox, so drop fields set to None.
        data = {key: value for key, value in data.items() if value is not None}
        return CreateQuizForm(data, user=self.user)

    def test_valid_input_gives_integer_ids(self):
        form = self.make_form(note_ids=[str(self.note.id)])
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["folder_ids"], [self.folder.id])
        self.assertEqual(form.cleaned_data["note_ids"], [self.note.id])
        self.assertTrue(form.cleaned_data["allow_multiple_choice"])
        self.assertFalse(form.cleaned_data["allow_multiple_select"])

    def test_other_users_folder_is_rejected(self):
        form = self.make_form(folder_ids=[str(self.other_folder.id)])
        self.assertFalse(form.is_valid())
        self.assertIn("folder_ids", form.errors)

    def test_other_users_note_is_rejected(self):
        form = self.make_form(folder_ids=[], note_ids=[str(self.other_note.id)])
        self.assertFalse(form.is_valid())
        self.assertIn("note_ids", form.errors)

    def test_no_folder_and_no_note_is_rejected(self):
        form = self.make_form(folder_ids=[], note_ids=[])
        self.assertFalse(form.is_valid())
        self.assertIn("Choose at least one folder or note.", form.non_field_errors())

    def test_no_question_type_is_rejected(self):
        form = self.make_form(allow_multiple_choice=None)
        self.assertFalse(form.is_valid())
        self.assertIn("Choose at least one question type.", form.non_field_errors())

    def test_each_new_type_can_be_selected_by_itself(self):
        for field in ("allow_multiple_select", "allow_fill_in_the_blank", "allow_short_answer"):
            with self.subTest(field=field):
                form = self.make_form(allow_multiple_choice=None, **{field: "on"})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertTrue(form.cleaned_data[field])

    def test_question_count_choices(self):
        for count, expected in [("7", False), ("8", True), ("9", False), ("10", True), ("15", True), ("16", False)]:
            with self.subTest(count=count):
                form = self.make_form(number_of_questions=count)
                self.assertEqual(form.is_valid(), expected)
                if expected:
                    self.assertEqual(form.cleaned_data["number_of_questions"], int(count))

    def test_difficulty_choices(self):
        for difficulty in ("easy", "medium", "hard"):
            with self.subTest(difficulty=difficulty):
                form = self.make_form(difficulty=difficulty)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["difficulty"], difficulty)
        self.assertIn("difficulty", self.make_form(difficulty="unknown").errors)

    def test_choices_list_only_own_folders_and_notes(self):
        form = CreateQuizForm(user=self.user)
        self.assertEqual(form.fields["folder_ids"].choices, [(self.folder.id, "OSINT")])
        self.assertEqual(form.fields["note_ids"].choices, [(self.note.id, "Tools")])
