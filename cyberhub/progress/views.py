from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import services

RECENT_RESULTS = 10


@login_required
@require_GET
def dashboard(request):
    """PTM dashboard. All numbers come from services, so AIM's /ptm later sees exactly the same stats."""
    summary = services.get_summary(request.user)
    # (label, value, icon) for each tile, in display order
    tiles = [
        ("Notes created", summary["notes_created"], "fa-note-sticky"),
        ("Quizzes", summary["quizzes_imported"], "fa-clipboard-question"),
        ("Questions in quizzes", summary["quiz_questions"], "fa-list-ol"),
        ("Quizzes completed", summary["quizzes_completed"], "fa-flag-checkered"),
        ("Questions answered", summary["questions_answered"], "fa-circle-question"),
        ("Right answers", summary["correct_answers"], "fa-check"),
        ("Wrong answers", summary["incorrect_answers"], "fa-xmark"),
        ("Accuracy", None if summary["accuracy_percent"] is None else f"{summary['accuracy_percent']}%", "fa-bullseye"),
    ]
    context = {
        "tiles": tiles,
        "weak_topics": services.get_weak_topics(request.user),
        "weak_below": services.WEAK_TOPIC_PERCENT,
        "history": services.get_quiz_history(request.user, limit=RECENT_RESULTS),
    }
    return render(request, "progress/dashboard.html", context)
