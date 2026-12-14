from datetime import datetime, timedelta, timezone as datetime_timezone
from io import StringIO
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from progress import services
from progress.models import ActivityEvent, BadgeAward


class StudyBadgeTests(TestCase):
    START = datetime(2025, 3, 1, 12, tzinfo=datetime_timezone.utc)

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="learner")
        cls.other_user = get_user_model().objects.create_user(username="other-learner")

    def record_note(self, note_id, folder_id, *, user=None):
        return services.record_event(
            user or self.user, "note_created", "ntt", data={"note_id": note_id, "folder_id": folder_id}
        )

    def earned(self, user=None):
        return services.get_earned_badge_slugs(user or self.user)

    def test_field_notes_requires_three_distinct_notes_in_five_distinct_folders(self):
        for folder_id in range(1, 5):
            for note_number in range(3):
                self.record_note(folder_id * 10 + note_number, folder_id)
        self.record_note(50, 5)
        self.record_note(51, 5)
        self.record_note(50, 5)  # Retried event in the same folder.
        self.record_note(10, 5)  # Another report for a note created in folder one.
        self.record_note(60, 5, user=self.other_user)
        services.record_event(self.user, "note_created", "ntt", data={"folder_id": 5})
        self.assertEqual(self.earned(), set())

        last_event = self.record_note(52, 5)
        self.assertEqual(self.earned(), {"field-notes"})
        self.assertEqual(self.earned(self.other_user), set())

        last_event.delete()
        self.record_note(70, 7)
        self.assertEqual(self.earned(), {"field-notes"})
        self.assertEqual(BadgeAward.objects.filter(user=self.user).count(), 1)

    def test_unbroken_orbit_requires_consecutive_qualifying_days(self):
        for offset in range(31):
            day = self.START + timedelta(days=offset)
            if offset == 15:
                services.record_event(self.user, "tab_viewed", "clv", occurred_at=day)
                services.record_event(self.other_user, "note_created", "ntt", occurred_at=day)
            else:
                services.record_event(self.user, "note_created", "ntt", occurred_at=day)
        services.record_event(self.user, "note_created", "ntt", occurred_at=self.START)
        self.assertEqual(self.earned(), set())

        # Quiz imports also count and can fill a gap during a backfill.
        services.record_event(self.user, "quiz_imported", "qef", occurred_at=self.START + timedelta(days=15))
        self.assertEqual(self.earned(), {"unbroken-orbit"})
        self.assertEqual(self.earned(self.other_user), set())

    @override_settings(TIME_ZONE="America/Toronto")
    def test_streak_uses_project_dates_at_midnight_and_daylight_saving(self):
        project_timezone = ZoneInfo("America/Toronto")
        first_day = datetime(2025, 3, 1, 23, 30, tzinfo=project_timezone)
        second_day = datetime(2025, 3, 2, 0, 30, tzinfo=project_timezone)

        with timezone.override("UTC"):
            services.record_event(self.user, "note_created", "ntt", occurred_at=first_day)
            for offset in range(29):
                services.record_event(
                    self.user, "note_created", "ntt", occurred_at=second_day + timedelta(days=offset)
                )
            self.assertEqual(self.earned(), set())

            last_day = second_day + timedelta(days=29)
            services.record_event(self.user, "quiz_completed", "qef", occurred_at=last_day)
            self.assertEqual(self.earned(), {"unbroken-orbit"})
            self.assertEqual(services.get_day_streak(self.user, today=last_day.date()), 31)

    def test_backfill_awards_for_past_events_and_can_be_repeated(self):
        events = []
        for offset in range(31):
            events.append(
                ActivityEvent(
                    user=self.user,
                    kind="note_created",
                    source="ntt",
                    occurred_at=self.START + timedelta(days=offset),
                    data={"note_id": offset + 1, "folder_id": offset % 5 + 1},
                )
            )
        ActivityEvent.objects.bulk_create(events)
        self.assertEqual(self.earned(), set())

        output = StringIO()
        call_command("ptm_backfill_study_badges", stdout=output)
        self.assertIn("Study badges awarded: 2.", output.getvalue())
        self.assertEqual(self.earned(), {"field-notes", "unbroken-orbit"})
        self.assertEqual(services.get_day_streak(self.user), 0)

        output = StringIO()
        call_command("ptm_backfill_study_badges", stdout=output)
        self.assertIn("Study badges awarded: 0.", output.getvalue())
        self.assertEqual(BadgeAward.objects.filter(user=self.user).count(), 2)
