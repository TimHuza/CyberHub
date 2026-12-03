from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

MIN_QUESTIONS = 8
MAX_QUESTIONS = 15


class QuizRequest(models.Model):
    """What the user asked Codex to generate. A Quiz is created from it by Upload Quiz."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        GENERATING = "generating", "Generating"
        READY = "ready", "Ready"
        IMPORTED = "imported", "Imported"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_requests")
    name = models.CharField(max_length=100)
    # "YYYY-MM-DD-HHMM": names this request's files in CODEX_SOURCES_DIR, so it must never repeat.
    stamp = models.CharField(max_length=15, unique=True)
    number_of_questions = models.PositiveSmallIntegerField(validators=[MinValueValidator(MIN_QUESTIONS), MaxValueValidator(MAX_QUESTIONS)])
    allow_multiple_choice = models.BooleanField(default=True)
    allow_true_false = models.BooleanField(default=False)
    allow_materials = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING)
    error_message = models.TextField(blank=True)
    # Set when the row is moved to the Bin (Settings → Bin); empty means it's in use.
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        # Validators only run in forms; these constraints also protect the database itself.
        constraints = [
            models.CheckConstraint(condition=Q(number_of_questions__gte=MIN_QUESTIONS, number_of_questions__lte=MAX_QUESTIONS), name="quiz_request_question_count_range"),
            models.CheckConstraint(condition=Q(allow_multiple_choice=True) | Q(allow_true_false=True), name="quiz_request_at_least_one_type"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.stamp})"


class Quiz(models.Model):
    """A finished quiz, imported from Codex's quiz JSON."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quizzes")
    # SET_NULL: cleaning up old requests must never delete a quiz.
    request = models.OneToOneField(QuizRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="quiz")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_pinned", "-created_at"]
        verbose_name_plural = "quizzes"

    def __str__(self) -> str:
        return self.name


class Question(models.Model):
    """One question of a quiz. Stored with the quiz so it stays the same if the source notes change."""

    class QuestionType(models.TextChoices):
        MULTIPLE_CHOICE = "multiple-choice", "Multiple choice"
        TRUE_OR_FALSE = "true-or-false", "True or false"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    order = models.PositiveSmallIntegerField()
    question_type = models.CharField(max_length=20, choices=QuestionType.choices)
    text = models.TextField()
    explanation = models.TextField(blank=True)

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["quiz", "order"], name="unique_question_order_in_quiz"),
        ]

    def __str__(self) -> str:
        return f"{self.order}. {self.text[:50]}"


class Choice(models.Model):
    """An answer option. True-or-false questions get two choices: "True" and "False"."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    order = models.PositiveSmallIntegerField()
    text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["question", "order"], name="unique_choice_order_in_question"),
            # At most one correct choice per question; "exactly one" is checked when importing.
            models.UniqueConstraint(fields=["question"], condition=Q(is_correct=True), name="one_correct_choice_per_question"),
        ]

    def __str__(self) -> str:
        return self.text


class QuizAttempt(models.Model):
    """One finished run through a quiz and its score. A quiz can be taken many times."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_attempts")
    # CASCADE: "Delete forever" on a quiz removes its attempts too; PTM will keep its own activity record.
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    score = models.PositiveSmallIntegerField()
    total = models.PositiveSmallIntegerField()
    finished_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-finished_at"]
        constraints = [
            models.CheckConstraint(condition=Q(score__lte=F("total")), name="quiz_attempt_score_not_above_total"),
        ]

    def __str__(self) -> str:
        return f"{self.quiz.name}: {self.score} / {self.total}"
