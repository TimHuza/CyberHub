"""PTM widgets for other apps' pages: {% load progress_tags %} then {% ptm_home_tiles %} / {% ptm_home_rings %}.

A template tag lets the home page (in core) show PTM numbers without core's Python importing progress.
"""
from django import template

from progress import services

register = template.Library()


@register.inclusion_tag("progress/_home_tiles.html", takes_context=True)
def ptm_home_tiles(context):
    """The featured badge, quiz count, and streak next to the welcome banner."""
    user = context["user"]
    summary = services.get_summary(user)
    return {
        "featured_badge": services.get_featured_badge(user),
        "tiles": [
            {"label": "Quizzes created", "icon": "fa-clipboard-question", "value": summary["quizzes_imported"]},
            {"label": "Day streak", "icon": "fa-fire", "value": services.get_day_streak(user)},
        ],
    }


@register.inclusion_tag("progress/_home_rings.html", takes_context=True)
def ptm_home_rings(context):
    """The three progress rings. A percent of None shows "—" (no data yet), not a misleading 0%."""
    user = context["user"]
    average = services.get_quiz_average(user)
    tab = services.get_most_viewed_tab(user)
    return {"rings": [
        {"label": "Quiz average", "percent": average, "caption": "All time" if average is not None else "No quiz results yet"},
        {"label": "Most visited tab", "percent": tab["percent"] if tab else None, "caption": tab["name"] if tab else "Open a command tab"},
        {
            "label": "Earned badges",
            "percent": services.get_earned_badge_percent(user),
            "caption": "View my badges",
            "url_name": "badges:gallery",
        },
    ]}
