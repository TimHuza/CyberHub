from django import forms

from notes import services as notes_services

from . import services as quiz_services
from .models import MAX_QUESTIONS, MIN_QUESTIONS, QuizRequest

DEFAULT_QUESTIONS = 10
QUESTION_COUNT_CHOICES = [
    (MIN_QUESTIONS, "Fewer"),
    (DEFAULT_QUESTIONS, "Standard (Default)"),
    (MAX_QUESTIONS, "More"),
]
DIFFICULTY_CHOICES = [
    (QuizRequest.Difficulty.EASY, "Easy"),
    (QuizRequest.Difficulty.MEDIUM, "Medium (Default)"),
    (QuizRequest.Difficulty.HARD, "Hard"),
]


class CreateQuizForm(forms.Form):
    """The Create Quiz pop-up.

    Field names match create_quiz_request()'s arguments, so the view can pass cleaned_data straight in.
    """

    name = forms.CharField(max_length=100)
    # Choices are filled in __init__ from the user's own folders and notes.
    folder_ids = forms.TypedMultipleChoiceField(label="Folders", coerce=int, required=False, widget=forms.CheckboxSelectMultiple)
    note_ids = forms.TypedMultipleChoiceField(label="Notes", coerce=int, required=False, widget=forms.CheckboxSelectMultiple)
    number_of_questions = forms.TypedChoiceField(label="Number of Questions", choices=QUESTION_COUNT_CHOICES, coerce=int, initial=DEFAULT_QUESTIONS, widget=forms.Select(attrs={"class": "form-select"}))
    difficulty = forms.ChoiceField(label="Level of Difficulty", choices=DIFFICULTY_CHOICES, initial=QuizRequest.Difficulty.MEDIUM, widget=forms.Select(attrs={"class": "form-select"}))
    allow_multiple_choice = forms.BooleanField(label="Multiple Choice", required=False, initial=True)
    allow_multiple_select = forms.BooleanField(label="Multiple Select", required=False, initial=True)
    allow_fill_in_the_blank = forms.BooleanField(label="Fill in the Blank", required=False)
    allow_short_answer = forms.BooleanField(label="Short Answer", required=False)
    allow_materials = forms.BooleanField(label="Allow course materials", required=False)
    send_to_notebooklm = forms.BooleanField(label="Send selected notes to NotebookLM", required=False)

    question_type_fields = ("allow_multiple_choice", "allow_multiple_select", "allow_fill_in_the_blank", "allow_short_answer")

    @property
    def question_type_options(self):
        return [self[name] for name in self.question_type_fields]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.show_notebooklm = quiz_services.can_send_to_notebooklm(user)
        # Read through NTT's services, never notes.models (CLAUDE.md integration rule).
        # Kept on the form so the template can draw the folder/note tree without querying again.
        self.user_folders = list(notes_services.get_folders(user))
        self.user_notes = list(notes_services.get_notes(user, folder_ids=[folder.id for folder in self.user_folders]))
        # Only the user's own IDs are valid choices, so another user's ID sent from an edited page
        # fails with "not a valid choice" before it ever reaches the service.
        self.fields["folder_ids"].choices = [(folder.id, folder.name) for folder in self.user_folders]
        self.fields["note_ids"].choices = [(note.id, note.title) for note in self.user_notes]

    def clean(self):
        # add_error (not raise) so every problem is shown at once, not one per submit.
        cleaned_data = super().clean()
        if not any(cleaned_data.get(name) for name in self.question_type_fields):
            self.add_error(None, "Choose at least one question type.")
        # Skip this check if a field already failed, so the user only sees the real problem.
        if "folder_ids" in cleaned_data and "note_ids" in cleaned_data and not cleaned_data["folder_ids"] and not cleaned_data["note_ids"]:
            self.add_error(None, "Choose at least one folder or note.")
        return cleaned_data


class UploadQuizForm(forms.Form):
    """The Upload Quiz pop-up: pick one of the user's quizzes that is ready to import."""

    quiz_request = forms.ModelChoiceField(queryset=QuizRequest.objects.none(), widget=forms.RadioSelect, empty_label=None, error_messages={"required": "Choose a quiz to import.", "invalid_choice": "That quiz is not ready to import."})

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the user's own importable requests are valid, so an edited page sending another
        # user's ID (or one that isn't ready) is rejected before import_quiz runs.
        self.fields["quiz_request"].queryset = quiz_services.importable_requests(user)
