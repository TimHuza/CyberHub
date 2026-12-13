from collections import defaultdict

from django import forms

from notes import services as notes_services

from .models import Conversation


class QuestionForm(forms.Form):
    question = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}),
    )
    folder_ids = forms.TypedMultipleChoiceField(
        label="Folders", coerce=int, required=False, widget=forms.CheckboxSelectMultiple,
        error_messages={"invalid_choice": "A selected folder is unavailable."},
    )
    note_ids = forms.TypedMultipleChoiceField(
        label="Notes", coerce=int, required=False, widget=forms.CheckboxSelectMultiple,
        error_messages={"invalid_choice": "A selected note is unavailable."},
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        # The picker only needs names and IDs, even for large notes.
        self.folders = list(notes_services.get_folders(user).values("id", "name", "parent_id"))
        folder_ids = [folder["id"] for folder in self.folders]
        self.notes = list(notes_services.get_notes(user, folder_ids=folder_ids).values("id", "title", "folder_id"))
        self.fields["folder_ids"].choices = [(folder["id"], folder["name"]) for folder in self.folders]
        self.fields["note_ids"].choices = [(note["id"], note["title"]) for note in self.notes]

    def source_folders(self):
        """Group picker rows by folder and restore selections after a failed POST."""
        selected_folders = set(self["folder_ids"].value() or [])
        selected_notes = set(self["note_ids"].value() or [])
        notes_by_folder = defaultdict(list)
        for note in self.notes:
            notes_by_folder[note["folder_id"]].append({
                **note, "checked": str(note["id"]) in selected_notes,
            })
        for folder in self.folders:
            yield {
                **folder,
                "checked": str(folder["id"]) in selected_folders,
                "notes": notes_by_folder[folder["id"]],
            }

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned

        folder_ids = cleaned["folder_ids"]
        note_ids = cleaned["note_ids"]
        if folder_ids or note_ids:
            notes = notes_services.get_notes(self.user, folder_ids=folder_ids, note_ids=note_ids)
            if not notes:
                raise forms.ValidationError("Your selection contains no notes. Choose another folder or note.")
            cleaned["source_notes"] = list(notes)
        else:
            cleaned["source_notes"] = []
        return cleaned


class ConversationTitleForm(forms.Form):
    title = forms.CharField(max_length=Conversation._meta.get_field("title").max_length)
