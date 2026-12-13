from dataclasses import dataclass

from django.urls import reverse

from .models import Category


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
