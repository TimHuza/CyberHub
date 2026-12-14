from datetime import datetime

from .models import ActivityEvent, BadgeAward


def award_quiz_badges(user_id: int) -> int:
    """Save newly earned quiz badges for one user and return how many were created."""
    attempts = (
        ActivityEvent.objects.filter(
            user_id=user_id,
            kind=ActivityEvent.Kind.QUIZ_COMPLETED,
            source=ActivityEvent.Source.QEF,
        )
        .order_by("occurred_at", "pk")
        .values_list("occurred_at", "data")
    )
    earned_slugs = set()
    seen_attempts = set()
    first_low_score_at: dict[int, datetime] = {}
    total_correct = 0

    for occurred_at, data in attempts.iterator():
        attempt_id = data.get("attempt_id")
        quiz_id = data.get("quiz_id")
        correct = data.get("correct")
        total = data.get("total")
        if not all(type(value) is int for value in (attempt_id, quiz_id, correct, total)):
            continue
        if attempt_id in seen_attempts or total <= 0 or not 0 <= correct <= total:
            continue

        seen_attempts.add(attempt_id)
        total_correct += correct

        if correct == total and total >= 10:
            earned_slugs.add("clean-sweep")
        if correct == total == 15:
            earned_slugs.add("perfect-at-full-power")

        # Compare the actual ratios without rounding to a whole percentage.
        if correct * 100 < total * 70:
            first_low_score_at.setdefault(quiz_id, occurred_at)
        low_score_at = first_low_score_at.get(quiz_id)
        if low_score_at is not None and low_score_at < occurred_at and correct * 100 >= total * 90:
            earned_slugs.add("comeback")

    if total_correct >= 200:
        earned_slugs.add("bicentury-cipher")

    added = 0
    for slug in sorted(earned_slugs):
        _, created = BadgeAward.objects.get_or_create(user_id=user_id, badge_slug=slug)
        added += int(created)
    return added
