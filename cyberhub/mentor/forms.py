from django import forms

from .models import Conversation


class QuestionForm(forms.Form):
    question = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}),
    )


class ConversationTitleForm(forms.Form):
    title = forms.CharField(max_length=Conversation._meta.get_field("title").max_length)
