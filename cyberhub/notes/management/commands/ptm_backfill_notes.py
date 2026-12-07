from django.core.management.base import BaseCommand

from notes.models import Note
from progress import services as progress_services


class Command(BaseCommand):
    help = "Report notes created before PTM existed to the PTM activity log. Safe to run more than once."

    def handle(self, *args, **options):
        added = skipped = 0
        for note in Note.objects.all():
            was_added = progress_services.record_event_once(
                note.user, "note_created", "ntt",
                data={"note_id": note.pk, "folder_id": note.folder_id},
                occurred_at=note.created_at, id_key="note_id",
            )
            if was_added:
                added += 1
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"Notes: added {added}, skipped {skipped} (already logged)."))
