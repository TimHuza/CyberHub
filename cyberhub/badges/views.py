from django import forms
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from progress import services as progress_services


@login_required
@require_GET
def gallery(request):
    context = {
        "badges": progress_services.get_badge_catalog(),
        "earned_slugs": progress_services.get_earned_badge_slugs(request.user),
    }
    return render(request, "badges/gallery.html", context)


@login_required
@require_GET
def detail(request, slug):
    award = progress_services.get_earned_badge(request.user, slug)
    if award is None:
        raise Http404("Badge not earned.")
    return render(request, "badges/detail.html", {"award": award})


@login_required
@require_POST
def feature(request, slug):
    if not progress_services.set_featured_badge(request.user, slug):
        raise Http404("Badge not earned.")
    return redirect("badges:detail", slug=slug)


@login_required
@require_GET
@never_cache
def pending_notification(request, slug):
    notification = progress_services.get_pending_badge_notification(request.user, slug)
    if notification is None:
        return HttpResponse(status=204)
    return render(request, "badges/_notification_modal.html", {"notification": notification})


@login_required
@require_POST
def update_notifications(request):
    action = request.POST.get("action")
    raw_ids = request.POST.getlist("award_id")
    if action not in ("dismiss", "seen") or not 1 <= len(raw_ids) <= len(progress_services.get_badge_catalog()):
        return HttpResponseBadRequest("Invalid badge notification.")

    id_field = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    try:
        award_ids = [id_field.clean(raw_id) for raw_id in raw_ids]
    except forms.ValidationError:
        return HttpResponseBadRequest("Invalid badge award ID.")

    if action == "dismiss":
        if len(award_ids) != 1:
            return HttpResponseBadRequest("Choose one badge notification to dismiss.")
        progress_services.dismiss_badge_notification(request.user, award_ids[0])
    else:
        progress_services.mark_badge_notifications_seen(request.user, award_ids)

    unread_count = sum(not item.pending for item in progress_services.get_badge_notifications(request.user))
    return JsonResponse({"unread_count": unread_count})
