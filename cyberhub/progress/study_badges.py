from collections import Counter
from datetime import date, timedelta

from django.utils import timezone

from .models import ActivityEvent, BadgeAward


# Only activity that the current study streak already recognizes.
STREAK_KINDS = (
    ActivityEvent.Kind.NOTE_CREATED,
    ActivityEvent.Kind.QUIZ_IMPORTED,
    ActivityEvent.Kind.QUIZ_COMPLETED,
)


def get_study_days(user_id: int) -> set[date]:
    """Return distinct dates of qualifying activity in the project time zone."""
    project_timezone = timezone.get_default_timezone()
    timestamps = ActivityEvent.objects.filter(user_id=user_id, kind__in=STREAK_KINDS).values_list(
        "occurred_at", flat=True
    )
    return {timezone.localdate(moment, project_timezone) for moment in timestamps}


def _has_organized_notes(user_id: int) -> bool:
    events = (
        ActivityEvent.objects.filter(
            user_id=user_id, kind=ActivityEvent.Kind.NOTE_CREATED, source=ActivityEvent.Source.NTT
        )
        .order_by("occurred_at", "pk")
        .values_list("data", flat=True)
    )
    seen_notes = set()
    notes_per_folder = Counter()
    qualifying_folders = 0
    for data in events.iterator():
        note_id = data.get("note_id")
        folder_id = data.get("folder_id")
        if type(note_id) is not int or type(folder_id) is not int or note_id in seen_notes:
            continue

        # The first recorded creation supplies the folder, even if a duplicate reports another one.
        seen_notes.add(note_id)
        notes_per_folder[folder_id] += 1
        if notes_per_folder[folder_id] == 3:
            qualifying_folders += 1
            if qualifying_folders == 5:
                return True
    return False


def _has_month_streak(user_id: int) -> bool:
    today = timezone.localdate(timezone=timezone.get_default_timezone())
    day_before = timedelta(days=1)
    previous_day = None
    streak = 0
    for day in sorted(get_study_days(user_id)):
        if day > today:
            break
        streak = streak + 1 if day - day_before == previous_day else 1
        if streak == 31:
            return True
        previous_day = day
    return False


def award_study_badges(user_id: int) -> int:
    """Save newly earned note and streak badges and return how many were created."""
    rules = {"field-notes": _has_organized_notes, "unbroken-orbit": _has_month_streak}
    existing = set(
        BadgeAward.objects.filter(user_id=user_id, badge_slug__in=rules).values_list("badge_slug", flat=True)
    )
    added = 0
    for slug, qualifies in rules.items():
        if slug not in existing and qualifies(user_id):
            _, created = BadgeAward.objects.get_or_create(user_id=user_id, badge_slug=slug)
            added += int(created)
    return added
