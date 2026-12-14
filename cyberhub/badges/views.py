from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_GET

from progress import services as progress_services


@login_required
@require_GET
def gallery(request):
    context = {
        "badges": progress_services.get_badge_catalog(),
        "earned_slugs": progress_services.get_earned_badge_slugs(request.user),
    }
    return render(request, "badges/gallery.html", context)
