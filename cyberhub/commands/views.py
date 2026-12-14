from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.markdown import render_markdown
from progress import services as progress_services

from . import services
from .models import Command, Tab


def _sidebar_context(active_tab=None):
    """Everything clv_base.html needs: the tab list, the active tab and the search data."""
    tabs = list(Tab.objects.all())
    # Plain data for clv_search.js. json_script in the template escapes it safely.
    search_data = [{"name": tab.name, "description": tab.description, "url": reverse("commands:tab_detail", args=[tab.pk])} for tab in tabs]
    return {"tabs": tabs, "active_tab": active_tab, "search_data": search_data}


@login_required
def library(request):
    """Landing page: intro, category search, a card for every tab and the Advanced command search."""
    # select_related joins category and tab into the same query, instead of one query per command.
    commands = Command.objects.select_related("category__tab").order_by("category__tab__order", "category__order", "order", "name")
    # The #command-<pk> part tells the tab page which row to scroll to and open.
    command_search_data = [
        {
            "name": command.name,
            "description": command.description,
            "location": f"{command.category.tab.name} › {command.category.name}",
            "url": reverse("commands:tab_detail", args=[command.category.tab_id]) + f"#command-{command.pk}",
        }
        for command in commands
    ]
    context = {**_sidebar_context(), "command_search_data": command_search_data}
    return render(request, "commands/library.html", context)


@login_required
def tab_detail(request, pk):
    """One tab with its categories and their commands."""
    tab = get_object_or_404(Tab, pk=pk)
    # Feeds PTM's "most visited tab". The name is kept so the stat still reads well if the tab is renamed or removed.
    progress_services.record_event(request.user, "tab_viewed", "clv", data={"tab_id": tab.pk, "tab_name": tab.name})
    # prefetch_related loads all commands in one extra query, not one query per category.
    categories = list(tab.categories.prefetch_related("commands"))

    for category in categories:
        for command in category.commands.all():
            # Rendered here (like NTT's note_detail) with the shared sanitizing renderer.
            command.parameters_html = render_markdown(command.parameters) if command.parameters else ""
            command.examples_html = render_markdown(command.examples) if command.examples else ""

    context = {
        **_sidebar_context(active_tab=tab),
        "tab": tab,
        "categories": categories,
        "favorite_ids": services.get_favorite_ids(request.user, tab.pk),
    }
    return render(request, "commands/tab_detail.html", context)


@login_required
@require_POST
def command_detail_opened(request, pk):
    command = get_object_or_404(Command.objects.select_related("category"), pk=pk)
    if not command.has_details:
        raise Http404("This command has no detail panel.")

    progress_services.record_event(
        request.user, "command_detail_opened", "clv",
        data={"command_id": command.pk, "tab_id": command.category.tab_id},
    )
    if progress_services.get_pending_badge_notification(request.user, "vault-explorer"):
        return JsonResponse({
            "notification_url": reverse("badges:pending_notification", kwargs={"slug": "vault-explorer"}),
        })
    return HttpResponse(status=204)


@login_required
@require_GET
def favorites(request):
    context = {**_sidebar_context(), "favorites": services.get_favorites(request.user)}
    return render(request, "commands/favorites.html", context)


@login_required
@require_POST
def set_favorite(request, pk):
    value = request.POST.get("favorite")
    if value not in ("1", "0"):
        return HttpResponseBadRequest("Choose whether to favorite this command.")

    command = get_object_or_404(Command.objects.select_related("category"), pk=pk)
    favorite = value == "1"
    badge_slug = services.set_command_favorite(request.user, command, favorite)

    if request.headers.get("Accept") == "application/json":
        data = {"favorite": favorite}
        if badge_slug:
            data["notification_url"] = reverse("badges:pending_notification", kwargs={"slug": badge_slug})
        return JsonResponse(data)

    if request.POST.get("source") == "favorites":
        return redirect("commands:favorites")
    return redirect("commands:tab_detail", pk=command.category.tab_id)
