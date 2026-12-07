from datetime import datetime, timezone as dt_timezone
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from notes.models import Folder, Note
from progress import services as progress_services

User = get_user_model()

OLD_DATE = datetime(2026, 10, 1, 9, 0, tzinfo=dt_timezone.utc)


class PtmBackfillNotesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        folder = Folder.objects.create(user=cls.user, name="Networking")
        # Created directly (not through the view), like notes made before PTM existed: no events yet.
        Note.objects.create(user=cls.user, folder=folder, title="Subnetting")
        Note.objects.create(user=cls.user, folder=folder, title="Ports")
        # created_at is auto_now_add, so an "old" date can only be set afterwards with update().
        Note.objects.update(created_at=OLD_DATE)

    def run_command(self) -> str:
        out = StringIO()
        call_command("ptm_backfill_notes", stdout=out)
        return out.getvalue()

    def test_logs_existing_notes(self):
        output = self.run_command()
        self.assertIn("added 2, skipped 0", output)
        self.assertEqual(progress_services.get_summary(self.user)["notes_created"], 2)

    def test_running_twice_adds_nothing(self):
        self.run_command()
        output = self.run_command()
        self.assertIn("added 0, skipped 2", output)
        self.assertEqual(progress_services.get_summary(self.user)["notes_created"], 2)
