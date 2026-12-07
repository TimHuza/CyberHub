from django.core.management.base import BaseCommand
from django.db.models import Count

from progress import services as progress_services
from quizzes.models import Quiz, QuizAttempt


class Command(BaseCommand):
    help = "Report quizzes and attempts made before PTM existed to the PTM activity log. Safe to run more than once."

    def handle(self, *args, **options):
        # Every quiz, binned ones too: they are still part of your history.
        added = skipped = 0
        for quiz in Quiz.objects.annotate(question_count=Count("questions")):
            was_added = progress_services.record_event_once(
                quiz.user, "quiz_imported", "qef",
                data={"quiz_id": quiz.id, "topic": quiz.name, "questions": quiz.question_count},
                occurred_at=quiz.created_at, id_key="quiz_id",
            )
            if was_added:
                added += 1
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"Quizzes: added {added}, skipped {skipped} (already logged)."))

        added = skipped = 0
        for attempt in QuizAttempt.objects.select_related("quiz"):
            was_added = progress_services.record_event_once(
                attempt.user, "quiz_completed", "qef",
                data={"attempt_id": attempt.id, "quiz_id": attempt.quiz.id, "topic": attempt.quiz.name,
                      "total": attempt.total, "correct": attempt.score, "incorrect": attempt.total - attempt.score},
                occurred_at=attempt.finished_at, id_key="attempt_id",
            )
            if was_added:
                added += 1
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"Attempts: added {added}, skipped {skipped} (already logged)."))
