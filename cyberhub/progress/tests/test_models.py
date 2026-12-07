from datetime import datetime, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.test import TestCase

from progress.models import ActivityEvent

User = get_user_model()


class ActivityEventModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")

    def make_event(self, day, kind=ActivityEvent.Kind.NOTE_CREATED):
        return ActivityEvent.objects.create(
            user=self.user, kind=kind, source=ActivityEvent.Source.NTT,
            occurred_at=datetime(2026, 12, day, 10, 0, tzinfo=dt_timezone.utc),
        )

    def test_data_defaults_to_empty_dict(self):
        event = self.make_event(1)
        event.refresh_from_db()
        self.assertEqual(event.data, {})

    def test_occurred_at_defaults_to_now(self):
        event = ActivityEvent.objects.create(user=self.user, kind=ActivityEvent.Kind.NOTE_CREATED, source=ActivityEvent.Source.NTT)
        self.assertIsNotNone(event.occurred_at)

    def test_newest_first(self):
        older = self.make_event(1)
        newer = self.make_event(2)
        self.assertEqual(list(ActivityEvent.objects.all()), [newer, older])

    def test_str_shows_kind_and_date(self):
        event = self.make_event(3, kind=ActivityEvent.Kind.QUIZ_COMPLETED)
        self.assertEqual(str(event), "Quiz completed (2026-12-03)")
