from datetime import datetime, timezone as dt_timezone
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from progress import services as progress_services
from quizzes.models import QuizAttempt

from .test_take_quiz import make_quiz

User = get_user_model()

OLD_DATE = datetime(2026, 10, 1, 9, 0, tzinfo=dt_timezone.utc)


class PtmBackfillQuizzesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        # Created directly (not through the services), like data from before PTM existed: no events yet.
        cls.quiz = make_quiz(cls.user)  # 2 questions
        QuizAttempt.objects.create(user=cls.user, quiz=cls.quiz, score=1, total=2)
        # finished_at is auto_now_add, so an "old" date can only be set afterwards with update().
        QuizAttempt.objects.update(finished_at=OLD_DATE)

    def run_command(self) -> str:
        out = StringIO()
        call_command("ptm_backfill_quizzes", stdout=out)
        return out.getvalue()

    def test_logs_existing_quizzes_and_attempts(self):
        output = self.run_command()
        self.assertIn("Quizzes: added 1, skipped 0", output)
        self.assertIn("Attempts: added 1, skipped 0", output)
        summary = progress_services.get_summary(self.user)
        self.assertEqual(
            (summary["quizzes_imported"], summary["quiz_questions"], summary["quizzes_completed"], summary["correct_answers"], summary["incorrect_answers"]),
            (1, 2, 1, 1, 1),
        )

    def test_attempt_keeps_original_date_and_topic(self):
        self.run_command()
        entry = progress_services.get_quiz_history(self.user)[0]
        self.assertEqual((entry["occurred_at"], entry["topic"]), (OLD_DATE, "Recon"))

    def test_running_twice_adds_nothing(self):
        self.run_command()
        output = self.run_command()
        self.assertIn("Quizzes: added 0, skipped 1", output)
        self.assertIn("Attempts: added 0, skipped 1", output)
        self.assertEqual(progress_services.get_summary(self.user)["quizzes_completed"], 1)
