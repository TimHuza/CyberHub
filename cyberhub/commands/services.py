from dataclasses import dataclass

from django.db import transaction
from django.urls import reverse

from progress import services as progress_services

from .models import Category, Command, CommandFavorite


@dataclass(frozen=True)
class CommandLink:
    name: str
    url: str


@dataclass(frozen=True)
class LibraryCategory:
    name: str
    tab_name: str
    commands: tuple[CommandLink, ...]


def list_category_commands(name: str) -> list[LibraryCategory]:
    """Find categories by name in the shared library, with links to their entries."""
    categories = (
        Category.objects.filter(name__iexact=name)
        .select_related("tab")
        .prefetch_related("commands")
        .order_by("tab__order", "tab__name", "order", "name")
    )
    results = []
    for category in categories:
        tab_url = reverse("commands:tab_detail", args=[category.tab_id])
        links = []
        for command in category.commands.all():
            if command.syntax or command.parameters or command.examples:
                anchor = f"command-{command.pk}"
            else:
                # Description-only rows have no anchor of their own on the tab page.
                anchor = f"category-{category.pk}"
            links.append(CommandLink(command.name, f"{tab_url}#{anchor}"))
        results.append(LibraryCategory(
            name=category.name,
            tab_name=category.tab.name,
            commands=tuple(links),
        ))
    return results


def get_favorites(user):
    return CommandFavorite.objects.filter(user=user).select_related("command__category__tab")


def get_favorite_ids(user, tab_id: int) -> set[int]:
    return set(
        CommandFavorite.objects.filter(user=user, command__category__tab_id=tab_id).values_list("command_id", flat=True)
    )


@transaction.atomic
def set_command_favorite(user, command: Command, favorite: bool) -> str | None:
    """Save the requested favorite state and return a pending badge slug, if any."""
    favorites = CommandFavorite.objects.filter(user=user)
    if not favorite:
        favorites.filter(command=command).delete()
        return None

    # Write first so SQLite serializes the insert and the following count.
    CommandFavorite.objects.bulk_create([CommandFavorite(user=user, command=command)], ignore_conflicts=True)
    return progress_services.record_command_favorite_milestone(user, favorites.count())
