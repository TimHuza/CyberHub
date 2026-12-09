from django.contrib.auth.decorators import login_required
from django.shortcuts import render

# Each component on the dashboard. When a component is built, set
# "url_name" to its URL name (e.g. "notes:list") and the card gets an Open button.
# "icon" is a Font Awesome icon name; "tile" is a CSS class for the coloured square.
COMPONENTS = [
    {"code": "NTT", "name": "Note Taker", "description": "Markdown notes organised in folders.",
     "icon": "fa-note-sticky", "tile": "ch-tile-cyan", "url_name": "notes:list"},
    {"code": "QEF", "name": "Quiz Exam Forge", "description": "Quizzes generated from your notes and material.",
     "icon": "fa-clipboard-question", "tile": "ch-tile-red", "url_name": "quizzes:home"},
    {"code": "CLV", "name": "Command Library Vault", "description": "Searchable commands in tabs and categories.",
     "icon": "fa-terminal", "tile": "ch-tile-violet", "url_name": "commands:library"},
    {"code": "AIM", "name": "Aster", "description": "Your local AI mentor for cybersecurity study.",
     "icon": "fa-robot", "tile": "ch-tile-cyan", "url_name": "mentor:chat"},
    {"code": "PTM", "name": "Progress Tracking Manager", "description": "Learning activity and statistics.",
     "icon": "fa-chart-line", "tile": "ch-tile-red", "url_name": "progress:dashboard"},
]

@login_required
def home(request):
    """Dashboard: welcome banner, PTM stats, component cards.

    The stats come from PTM's template tags in home.html, so core never imports the progress app.
    """
    return render(request, "core/home.html")
