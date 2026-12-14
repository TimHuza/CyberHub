from django.conf import settings
from django.db import models
from django.utils import timezone


class ActivityEvent(models.Model):
    """One learning activity (note created, quiz finished, ...). Stats are computed from these rows."""

    class Kind(models.TextChoices):
        NOTE_CREATED = "note_created", "Note created"
        QUIZ_IMPORTED = "quiz_imported", "Quiz imported"
        QUIZ_COMPLETED = "quiz_completed", "Quiz completed"
        TAB_VIEWED = "tab_viewed", "Command tab viewed"
        COMMAND_DETAIL_OPENED = "command_detail_opened", "Command detail opened"
        ASTER_COMMAND_COMPLETED = "aster_command_completed", "Aster command completed"
        COMMAND_FAVORITE_MILESTONE = "command_favorite_milestone", "Command favorites milestone"

    class Source(models.TextChoices):
        NTT = "ntt", "Note Taker"
        QEF = "qef", "Quiz Exam Forge"
        CLV = "clv", "Command Library Vault"
        AIM = "aim", "Aster"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activity_events")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    source = models.CharField(max_length=10, choices=Source.choices)
    # default (not auto_now_add) so the backfill can keep the original date
    occurred_at = models.DateTimeField(default=timezone.now)
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["user", "kind", "occurred_at"])]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} ({self.occurred_at:%Y-%m-%d})"


class BadgeAward(models.Model):
    """A permanent record of a badge earned by one user."""

    class NotificationState(models.TextChoices):
        PENDING = "pending", "Pending popup"
        UNREAD = "unread", "Unread"
        SEEN = "seen", "Seen"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="badge_awards")
    badge_slug = models.SlugField()
    awarded_at = models.DateTimeField(auto_now_add=True)
    notification_state = models.CharField(max_length=7, choices=NotificationState.choices, default=NotificationState.PENDING)
    is_featured = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "badge_slug"], name="progress_unique_user_badge"),
            models.UniqueConstraint(
                fields=["user"], condition=models.Q(is_featured=True), name="progress_one_featured_badge"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.badge_slug} (user {self.user_id})"
