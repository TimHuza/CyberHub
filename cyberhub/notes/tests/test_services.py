from django.contrib.auth import get_user_model
from django.test import TestCase

from notes.models import Folder, Note
from notes.services import get_folders, get_notes

User = get_user_model()


class NoteServicesTests(TestCase):
    """Folder tree used by every test:

    owner:  Networking ── Subnetting ── Lesson 1
            Linux
    other:  Secret
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

        cls.networking = Folder.objects.create(user=cls.user, name="Networking")
        cls.subnetting = Folder.objects.create(user=cls.user, parent=cls.networking, name="Subnetting")
        cls.lesson = Folder.objects.create(user=cls.user, parent=cls.subnetting, name="Lesson 1")
        cls.linux = Folder.objects.create(user=cls.user, name="Linux")
        cls.secret = Folder.objects.create(user=cls.other_user, name="Secret")

        cls.osi_note = Note.objects.create(user=cls.user, folder=cls.networking, title="OSI model")
        cls.cidr_note = Note.objects.create(user=cls.user, folder=cls.subnetting, title="CIDR")
        cls.mask_note = Note.objects.create(user=cls.user, folder=cls.lesson, title="Masks")
        cls.grep_note = Note.objects.create(user=cls.user, folder=cls.linux, title="grep")
        cls.secret_note = Note.objects.create(user=cls.other_user, folder=cls.secret, title="Passwords")

    def test_get_folders_returns_only_own_folders(self):
        folders = set(get_folders(self.user))
        self.assertEqual(folders, {self.networking, self.subnetting, self.lesson, self.linux})

    def test_choosing_folder_includes_nested_subfolders(self):
        notes = set(get_notes(self.user, folder_ids=[self.networking.id]))
        self.assertEqual(notes, {self.osi_note, self.cidr_note, self.mask_note})

    def test_choosing_single_notes_by_id(self):
        notes = set(get_notes(self.user, note_ids=[self.grep_note.id, self.osi_note.id]))
        self.assertEqual(notes, {self.grep_note, self.osi_note})

    def test_mixing_folders_and_notes_has_no_duplicates(self):
        # cidr_note is inside Subnetting AND chosen by ID, but must appear only once.
        notes = list(get_notes(self.user, folder_ids=[self.subnetting.id], note_ids=[self.cidr_note.id, self.grep_note.id]))
        self.assertEqual(len(notes), 3)
        self.assertEqual(set(notes), {self.cidr_note, self.mask_note, self.grep_note})

    def test_other_users_ids_return_nothing(self):
        notes = get_notes(self.user, folder_ids=[self.secret.id], note_ids=[self.secret_note.id])
        self.assertFalse(notes.exists())

    def test_choosing_nothing_returns_empty(self):
        self.assertFalse(get_notes(self.user).exists())
        self.assertFalse(get_notes(self.user, folder_ids=[], note_ids=[]).exists())
