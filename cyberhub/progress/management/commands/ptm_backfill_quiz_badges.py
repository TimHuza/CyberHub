from django.core.management.base import BaseCommand

from progress.models import ActivityEvent
from progress.quiz_badges import award_quiz_badges


class Command(BaseCommand):
    help = "Award quiz badges from existing PTM quiz events. Safe to run more than once."

    def handle(self, *args, **options):
        user_ids = (
            ActivityEvent.objects.filter(kind=ActivityEvent.Kind.QUIZ_COMPLETED, source=ActivityEvent.Source.QEF)
            .order_by("user_id")
            .values_list("user_id", flat=True)
            .distinct()
        )
        added = 0
        for user_id in user_ids:
            added += award_quiz_badges(user_id)
        self.stdout.write(self.style.SUCCESS(f"Quiz badges awarded: {added}."))
