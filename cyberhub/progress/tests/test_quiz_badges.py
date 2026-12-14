from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from progress import services
from progress.models import ActivityEvent, BadgeAward


class QuizBadgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="learner")
        cls.other_user = get_user_model().objects.create_user(username="other-learner")

    def complete_quiz(self, attempt_id, correct, total=10, *, quiz_id=1, occurred_at=None, user=None):
        return services.record_event(
            user or self.user,
            "quiz_completed",
            "qef",
            data={"attempt_id": attempt_id, "quiz_id": quiz_id, "correct": correct, "total": total},
            occurred_at=occurred_at,
        )

    def earned(self):
        return services.get_earned_badge_slugs(self.user)

    def test_bicentury_counts_retakes_but_ignores_duplicate_attempt_events(self):
        for attempt_id in range(1, 20):
            self.complete_quiz(attempt_id, 10)
        self.complete_quiz(20, 9)
        self.complete_quiz(1, 10)
        self.assertNotIn("bicentury-cipher", self.earned())

        self.complete_quiz(21, 1)
        self.assertIn("bicentury-cipher", self.earned())

    def test_perfect_quiz_thresholds(self):
        self.complete_quiz(1, 9, 9)
        self.complete_quiz(2, 14, 15)
        self.assertEqual(self.earned(), set())

        self.complete_quiz(3, 10, 10)
        self.assertEqual(self.earned(), {"clean-sweep"})

        self.complete_quiz(4, 15, 15)
        self.assertEqual(self.earned(), {"clean-sweep", "perfect-at-full-power"})

    def test_comeback_compares_unrounded_scores_on_the_same_quiz(self):
        start = timezone.now() - timedelta(days=1)
        self.complete_quiz(1, 7, occurred_at=start)
        self.complete_quiz(2, 9, occurred_at=start + timedelta(minutes=1))
        self.complete_quiz(3, 699, 1000, occurred_at=start + timedelta(minutes=2))
        self.complete_quiz(4, 9, quiz_id=2, occurred_at=start + timedelta(minutes=3))
        self.complete_quiz(5, 899, 1000, occurred_at=start + timedelta(minutes=4))
        self.assertNotIn("comeback", self.earned())

        self.complete_quiz(6, 9, occurred_at=start + timedelta(minutes=5))
        self.assertIn("comeback", self.earned())

    def test_comeback_requires_a_later_attempt(self):
        start = timezone.now() - timedelta(days=1)
        self.complete_quiz(1, 9, occurred_at=start)
        self.complete_quiz(2, 6, occurred_at=start + timedelta(minutes=1))
        self.complete_quiz(3, 9, occurred_at=start + timedelta(minutes=1))
        self.assertNotIn("comeback", self.earned())

    def test_legacy_events_without_an_attempt_id_do_not_earn_awards(self):
        services.record_event(self.user, "quiz_completed", "qef", data={"quiz_id": 1, "correct": 15, "total": 15})
        self.assertEqual(self.earned(), set())

    def test_awards_are_permanent_and_belong_to_the_learner(self):
        attempt = self.complete_quiz(1, 15, 15)
        self.complete_quiz(2, 8)
        attempt.delete()
        self.complete_quiz(3, 7)
        self.complete_quiz(4, 8, user=self.other_user)

        self.assertEqual(self.earned(), {"clean-sweep", "perfect-at-full-power"})
        self.assertEqual(services.get_earned_badge_slugs(self.other_user), set())
        self.assertEqual(BadgeAward.objects.filter(user=self.user).count(), 2)

    def test_backfill_awards_historical_badges_once(self):
        ActivityEvent.objects.create(
            user=self.user,
            kind="quiz_completed",
            source="qef",
            occurred_at=timezone.now() - timedelta(days=30),
            data={"attempt_id": 1, "quiz_id": 1, "correct": 15, "total": 15},
        )
        self.assertEqual(self.earned(), set())

        output = StringIO()
        call_command("ptm_backfill_quiz_badges", stdout=output)
        self.assertIn("Quiz badges awarded: 2.", output.getvalue())
        self.assertEqual(self.earned(), {"clean-sweep", "perfect-at-full-power"})

        output = StringIO()
        call_command("ptm_backfill_quiz_badges", stdout=output)
        self.assertIn("Quiz badges awarded: 0.", output.getvalue())
        self.assertEqual(BadgeAward.objects.filter(user=self.user).count(), 2)
