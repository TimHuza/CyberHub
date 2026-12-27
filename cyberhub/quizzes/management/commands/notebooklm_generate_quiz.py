from django.core.management.base import BaseCommand, CommandError

from quizzes.notebooklm_generation import generate_notebooklm_quiz
from quizzes.services import QuizRequestError


class Command(BaseCommand):
    help = "Send one QEF request's exported notes to NotebookLM and prepare the quiz for Upload Quiz."

    def add_arguments(self, parser):
        parser.add_argument("request_id", type=int, help="ID of the QEF request to generate.")
        parser.add_argument("--notebook", required=True, help="ID of the destination NotebookLM notebook.")
        parser.add_argument("--profile", default="default", help="Signed-in notebooklm-py profile.")

    def handle(self, *args, **options):
        request_id = options["request_id"]
        try:
            generate_notebooklm_quiz(request_id, notebook_id=options["notebook"], profile=options["profile"])
        except QuizRequestError as error:
            raise CommandError(str(error)) from None
        self.stdout.write(self.style.SUCCESS(f"Quiz request {request_id} is ready. Open QEF and choose Upload Quiz."))
