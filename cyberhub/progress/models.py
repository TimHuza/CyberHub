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

    class Source(models.TextChoices):
        NTT = "ntt", "Note Taker"
        QEF = "qef", "Quiz Exam Forge"
        CLV = "clv", "Command Library Vault"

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

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="badge_awards")
    badge_slug = models.SlugField()
    awarded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "badge_slug"], name="progress_unique_user_badge"),
        ]

    def __str__(self) -> str:
        return f"{self.badge_slug} (user {self.user_id})"
