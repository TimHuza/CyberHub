from time import sleep

from django.core.management.base import BaseCommand
from django.utils import timezone

from quizzes.models import QuizRequest
from quizzes.notebooklm_generation import generate_notebooklm_quiz
from quizzes.services import QuizRequestError


class Command(BaseCommand):
    help = "Process Create Quiz requests that explicitly opted into NotebookLM."
    poll_seconds = 5

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process at most one queued request and exit.")

    def handle(self, *args, **options):
        try:
            if options["once"]:
                self._process_next_request()
                return

            self.stdout.write("Waiting for NotebookLM quiz requests. Press Ctrl+C to stop.")
            while True:
                if not self._process_next_request():
                    sleep(self.poll_seconds)
        except KeyboardInterrupt:
            self.stdout.write("NotebookLM worker stopped.")

    def _process_next_request(self) -> bool:
        waiting = QuizRequest.objects.filter(deleted_at__isnull=True, status=QuizRequest.Status.WAITING)
        quiz_request = waiting.exclude(notebooklm_notebook_id="").order_by("created_at", "pk").first()
        if quiz_request is None:
            return False

        try:
            generate_notebooklm_quiz(
                quiz_request.pk,
                notebook_id=quiz_request.notebooklm_notebook_id,
                profile=quiz_request.notebooklm_profile,
                retry_failed=False,
            )
        except QuizRequestError as error:
            # Preflight errors can happen before the generator claims the request.
            waiting.filter(pk=quiz_request.pk).update(
                status=QuizRequest.Status.FAILED, error_message=str(error), updated_at=timezone.now(),
            )
            self.stderr.write(f"Quiz request {quiz_request.pk}: {error}")
        else:
            self.stdout.write(self.style.SUCCESS(f"Quiz request {quiz_request.pk} is ready for Upload Quiz."))
        return True
