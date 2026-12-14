from django.core.management.base import BaseCommand

from progress.models import ActivityEvent
from progress.study_badges import STREAK_KINDS, award_study_badges


class Command(BaseCommand):
    help = "Award Field Notes and Unbroken Orbit from existing PTM activity. Safe to run more than once."

    def handle(self, *args, **options):
        user_ids = (
            ActivityEvent.objects.filter(kind__in=STREAK_KINDS)
            .order_by("user_id")
            .values_list("user_id", flat=True)
            .distinct()
        )
        added = 0
        for user_id in user_ids:
            added += award_study_badges(user_id)
        self.stdout.write(self.style.SUCCESS(f"Study badges awarded: {added}."))
