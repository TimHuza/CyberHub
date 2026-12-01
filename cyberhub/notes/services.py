"""Read-only functions that other components (QEF, AIM) use to read NTT data.

Other apps call these instead of importing notes.models directly.
"""
from django.db.models import Q

from .models import Folder, Note


def get_folders(user):
    """Return all of the user's folders (top-level and sub-folders)."""
    return Folder.objects.filter(user=user).select_related("parent")


def _with_subfolder_ids(user, folder_ids):
    """Return the given folder IDs plus the IDs of every folder nested inside them."""
    found = set()
    to_visit = list(Folder.objects.filter(user=user, id__in=folder_ids).values_list("id", flat=True))
    while to_visit:
        found.update(to_visit)
        to_visit = list(Folder.objects.filter(user=user, parent_id__in=to_visit).exclude(id__in=found).values_list("id", flat=True))
    return found


def get_notes(user, folder_ids=None, note_ids=None):
    """Return the user's notes from the chosen folders (sub-folders included) and/or the chosen notes."""
    folder_ids = folder_ids or []
    note_ids = note_ids or []
    if not folder_ids and not note_ids:
        return Note.objects.none()
    all_folder_ids = _with_subfolder_ids(user, folder_ids)
    return Note.objects.filter(user=user).filter(Q(folder_id__in=all_folder_ids) | Q(id__in=note_ids)).select_related("folder")
