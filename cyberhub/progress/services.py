"""PTM's public API. Other apps report activity with record_event() and read stats with the get_* functions.

Statistics are always computed from the event log, never stored, so they can't drift out of sync.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db import transaction
from django.utils import timezone

from progress.badge_catalog import BADGE_CATALOG, BadgeDefinition
from progress.models import ActivityEvent, BadgeAward
from progress.quiz_badges import award_quiz_badges
from progress.study_badges import STREAK_KINDS, award_study_badges, get_study_days

# A topic whose average score is below this percent counts as "needs more study".
WEAK_TOPIC_PERCENT = 70

ASTER_COMMAND_BADGES = {
    "/getasterbdg": "aster-insider",
    "/feynman": "teach-it-back",
}
_BADGES_BY_SLUG = {badge.slug: badge for badge in BADGE_CATALOG}

# ---------- Recording ----------

def record_event(user, kind: str, source: str, data: dict | None = None, occurred_at: datetime | None = None) -> ActivityEvent:
    """The single way into PTM: log one learning activity.

    kind/source must be ActivityEvent.Kind / ActivityEvent.Source values.
    occurred_at is only for backfilling past activity; normally it is "now".
    """
    # Fail loudly on a typo: a misspelled kind would silently never be counted.
    if kind not in ActivityEvent.Kind.values:
        raise ValueError(f"Unknown event kind: {kind!r}")
    if source not in ActivityEvent.Source.values:
        raise ValueError(f"Unknown event source: {source!r}")

    event = ActivityEvent(user=user, kind=kind, source=source, data=data or {})
    if occurred_at is not None:
        event.occurred_at = occurred_at
    is_command_open = kind == ActivityEvent.Kind.COMMAND_DETAIL_OPENED and source == ActivityEvent.Source.CLV
    if kind not in STREAK_KINDS and not is_command_open:
        event.save()
        return event

    with transaction.atomic():
        event.save()
        if is_command_open:
            _award_vault_explorer(event.user_id)
        else:
            if kind == ActivityEvent.Kind.QUIZ_COMPLETED and source == ActivityEvent.Source.QEF:
                award_quiz_badges(event.user_id)
            award_study_badges(event.user_id)
    return event


def record_event_once(user, kind: str, source: str, data: dict, occurred_at: datetime, id_key: str) -> bool:
    """Like record_event, but skipped if an event of this kind with the same data[id_key] exists. For backfills.

    Returns True if the event was added, False if it was already logged.
    """
    # data__<key> looks inside the JSON field, e.g. data__note_id=5
    if ActivityEvent.objects.filter(user=user, kind=kind, **{f"data__{id_key}": data[id_key]}).exists():
        return False
    record_event(user, kind, source, data, occurred_at)
    return True


def _award_vault_explorer(user_id: int) -> None:
    awards = BadgeAward.objects.filter(user_id=user_id, badge_slug="vault-explorer")
    if awards.exists():
        return

    opened_tabs = (
        ActivityEvent.objects.filter(
            user_id=user_id, kind=ActivityEvent.Kind.COMMAND_DETAIL_OPENED, source=ActivityEvent.Source.CLV
        )
        .order_by()
        .values_list("data__tab_id", flat=True)
    )
    distinct_tabs = {tab_id for tab_id in opened_tabs if type(tab_id) is int and tab_id > 0}
    if len(distinct_tabs) >= 3:
        awards.get_or_create(user_id=user_id, badge_slug="vault-explorer")


@transaction.atomic
def record_aster_badge_command(user, command: str) -> str | None:
    """Record a successful badge command and return the slug if its popup is pending."""
    slug = ASTER_COMMAND_BADGES.get(command)
    if slug is None:
        return None

    record_event(user, ActivityEvent.Kind.ASTER_COMMAND_COMPLETED, ActivityEvent.Source.AIM, data={"command": command})
    award, _ = BadgeAward.objects.get_or_create(user=user, badge_slug=slug)
    return slug if award.notification_state == BadgeAward.NotificationState.PENDING else None


@transaction.atomic
def record_command_favorite_milestone(user, favorite_count: int) -> str | None:
    """Award Quick Reference from the current count reported by the Command Library."""
    if favorite_count < 5:
        return None

    slug = "quick-reference"
    award, created = BadgeAward.objects.get_or_create(user=user, badge_slug=slug)
    if created:
        record_event(
            user, ActivityEvent.Kind.COMMAND_FAVORITE_MILESTONE, ActivityEvent.Source.CLV,
            data={"favorite_count": favorite_count},
        )
    return slug if award.notification_state == BadgeAward.NotificationState.PENDING else None


# ---------- Queries ----------

def get_badge_catalog() -> tuple[BadgeDefinition, ...]:
    """Return the badge definitions shared by all users."""
    return BADGE_CATALOG


def get_earned_badge_slugs(user) -> set[str]:
    """Return the IDs of badges awarded to this user."""
    return set(BadgeAward.objects.filter(user=user).values_list("badge_slug", flat=True))


def get_earned_badge_percent(user) -> int:
    earned = get_earned_badge_slugs(user) & _BADGES_BY_SLUG.keys()
    return _percent(len(earned), len(BADGE_CATALOG)) or 0


@dataclass(frozen=True)
class EarnedBadge:
    badge: BadgeDefinition
    is_featured: bool


def get_earned_badge(user, slug: str) -> EarnedBadge | None:
    badge = _BADGES_BY_SLUG.get(slug)
    if badge is None:
        return None

    featured = BadgeAward.objects.filter(user=user, badge_slug=slug).values_list("is_featured", flat=True).first()
    return EarnedBadge(badge, featured) if featured is not None else None


def get_featured_badge(user) -> BadgeDefinition | None:
    slug = BadgeAward.objects.filter(user=user, is_featured=True).values_list("badge_slug", flat=True).first()
    return _BADGES_BY_SLUG.get(slug) if slug is not None else None


@transaction.atomic
def set_featured_badge(user, slug: str) -> bool:
    """Feature an earned badge and return False if this user has no matching award."""
    if slug not in _BADGES_BY_SLUG:
        return False

    awards = BadgeAward.objects.filter(user=user)
    # Clear the old selection first so the unique constraint holds during a switch.
    awards.filter(is_featured=True).exclude(badge_slug=slug).update(is_featured=False)
    if not awards.filter(badge_slug=slug).update(is_featured=True):
        transaction.set_rollback(True)
        return False
    return True


@dataclass(frozen=True)
class BadgeNotification:
    award_id: int
    badge: BadgeDefinition
    pending: bool


def get_badge_notifications(user) -> tuple[BadgeNotification, ...]:
    """Return the user's unseen awards, oldest first."""
    unseen = (
        BadgeAward.objects.filter(user=user, badge_slug__in=_BADGES_BY_SLUG)
        .exclude(notification_state=BadgeAward.NotificationState.SEEN)
        .order_by("awarded_at", "pk")
        .values_list("pk", "badge_slug", "notification_state")
    )
    return tuple(
        BadgeNotification(award_id, _BADGES_BY_SLUG[slug], state == BadgeAward.NotificationState.PENDING)
        for award_id, slug, state in unseen
    )


def get_pending_badge_notification(user, slug: str) -> BadgeNotification | None:
    return next((item for item in get_badge_notifications(user) if item.pending and item.badge.slug == slug), None)


def dismiss_badge_notification(user, award_id: int) -> None:
    BadgeAward.objects.filter(
        user=user, pk=award_id, notification_state=BadgeAward.NotificationState.PENDING
    ).update(notification_state=BadgeAward.NotificationState.UNREAD)


def mark_badge_notifications_seen(user, award_ids: list[int]) -> None:
    (
        BadgeAward.objects.filter(user=user, pk__in=award_ids)
        .exclude(notification_state=BadgeAward.NotificationState.SEEN)
        .update(notification_state=BadgeAward.NotificationState.SEEN)
    )


def _percent(part: int, whole: int) -> int | None:
    """Whole-number percent, or None when there is nothing to measure (avoids a misleading 0%)."""
    return round(part * 100 / whole) if whole else None


def _completed_quizzes(user):
    return ActivityEvent.objects.filter(user=user, kind=ActivityEvent.Kind.QUIZ_COMPLETED)


def get_summary(user) -> dict:
    """Overall totals: notes, quizzes, answers and accuracy."""
    events = ActivityEvent.objects.filter(user=user)
    imported = events.filter(kind=ActivityEvent.Kind.QUIZ_IMPORTED)
    # Summed in Python: a personal app has few events, and this stays readable.
    # Move it into the database if it ever becomes slow.
    quiz_questions = sum(data.get("questions", 0) for data in imported.values_list("data", flat=True))
    answered = correct = 0
    for data in _completed_quizzes(user).values_list("data", flat=True):
        answered += data.get("total", 0)
        correct += data.get("correct", 0)

    return {
        "notes_created": events.filter(kind=ActivityEvent.Kind.NOTE_CREATED).count(),
        "quizzes_imported": imported.count(),
        "quiz_questions": quiz_questions,
        "quizzes_completed": _completed_quizzes(user).count(),
        "questions_answered": answered,
        "correct_answers": correct,
        "incorrect_answers": answered - correct,
        "accuracy_percent": _percent(correct, answered),
    }


def get_quiz_history(user, limit: int | None = None) -> list[dict]:
    """Finished quiz attempts, newest first."""
    events = _completed_quizzes(user)
    if limit is not None:
        events = events[:limit]

    history = []
    for event in events:
        total = event.data.get("total", 0)
        correct = event.data.get("correct", 0)
        history.append({
            "occurred_at": event.occurred_at,
            "quiz_id": event.data.get("quiz_id"),
            "topic": event.data.get("topic", ""),
            "total": total,
            "correct": correct,
            "incorrect": total - correct,
            "percent": _percent(correct, total),
        })
    return history


def get_weak_topics(user, below_percent: int = WEAK_TOPIC_PERCENT) -> list[dict]:
    """Topics whose average score is below below_percent, weakest first."""
    # topic -> [correct, total], added up over every attempt
    totals: dict[str, list[int]] = {}
    attempts: dict[str, int] = {}
    for data in _completed_quizzes(user).values_list("data", flat=True):
        topic = data.get("topic", "")
        topic_totals = totals.setdefault(topic, [0, 0])
        topic_totals[0] += data.get("correct", 0)
        topic_totals[1] += data.get("total", 0)
        attempts[topic] = attempts.get(topic, 0) + 1

    weak = []
    for topic, (correct, total) in totals.items():
        percent = _percent(correct, total)
        if percent is not None and percent < below_percent:
            weak.append({"topic": topic, "attempts": attempts[topic], "percent": percent})
    return sorted(weak, key=lambda item: item["percent"])


def get_quiz_average(user) -> int | None:
    """Average score of all finished attempts, each attempt weighing the same (2/10 and 5/5 -> 60%)."""
    scores = [
        data.get("correct", 0) / data["total"]
        for data in _completed_quizzes(user).values_list("data", flat=True)
        if data.get("total")
    ]
    return round(sum(scores) * 100 / len(scores)) if scores else None


def get_day_streak(user, today: date | None = None) -> int:
    """Consecutive days with activity, ending today, or yesterday if nothing has happened yet today.

    Counting from yesterday means the streak doesn't drop to 0 every morning, only after a missed day.
    Days are in the project's TIME_ZONE setting.
    """
    today = today or timezone.localdate(timezone=timezone.get_default_timezone())
    active_days = get_study_days(user.pk)

    day = today if today in active_days else today - timedelta(days=1)
    streak = 0
    while day in active_days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def get_most_viewed_tab(user) -> dict | None:
    """The CLV tab opened most often: {"name", "visits", "percent" of all tab visits}. None if no visits yet."""
    visits = Counter()
    names = {}
    # Oldest first, so the newest name wins if a tab was renamed.
    for data in ActivityEvent.objects.filter(user=user, kind=ActivityEvent.Kind.TAB_VIEWED).order_by("occurred_at").values_list("data", flat=True):
        tab_id = data.get("tab_id")
        visits[tab_id] += 1
        names[tab_id] = data.get("tab_name", "")

    if not visits:
        return None
    tab_id, count = visits.most_common(1)[0]
    return {"name": names[tab_id], "visits": count, "percent": _percent(count, sum(visits.values()))}
