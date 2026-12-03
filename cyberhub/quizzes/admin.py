from django.contrib import admin

from .models import Choice, Question, Quiz, QuizAttempt, QuizRequest


@admin.register(QuizRequest)
class QuizRequestAdmin(admin.ModelAdmin):
    list_display = ["name", "stamp", "user", "status", "number_of_questions", "created_at"]
    list_filter = ["status"]
    search_fields = ["name", "stamp"]


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "is_pinned", "created_at"]
    search_fields = ["name"]
    inlines = [QuestionInline]


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 0


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ["__str__", "quiz", "question_type"]
    list_filter = ["question_type"]
    inlines = [ChoiceInline]


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ["quiz", "user", "score", "total", "finished_at"]
