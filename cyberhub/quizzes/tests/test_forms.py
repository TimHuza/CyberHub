from django.contrib.auth import get_user_model
from django.test import TestCase

# Test setup only: app code reads notes through notes.services, never these models.
from notes.models import Folder, Note
from quizzes.forms import CreateQuizForm

User = get_user_model()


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
        data = {"name": "OSINT basics", "folder_ids": [str(self.folder.id)], "note_ids": [], "number_of_questions": "10", "allow_multiple_choice": "on"}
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
        self.assertFalse(form.cleaned_data["allow_true_false"])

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

    def test_question_count_limits(self):
        for count, expected in [("7", False), ("8", True), ("15", True), ("16", False)]:
            with self.subTest(count=count):
                self.assertEqual(self.make_form(number_of_questions=count).is_valid(), expected)

    def test_choices_list_only_own_folders_and_notes(self):
        form = CreateQuizForm(user=self.user)
        self.assertEqual(form.fields["folder_ids"].choices, [(self.folder.id, "OSINT")])
        self.assertEqual(form.fields["note_ids"].choices, [(self.note.id, "Tools")])
