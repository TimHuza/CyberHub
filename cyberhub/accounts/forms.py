from django import forms
from django.contrib.auth.forms import BaseUserCreationForm, SetPasswordForm, UsernameField
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError

from .models import User


class DisplayNameField(forms.CharField):
    def __init__(self):
        super().__init__(label="Name", max_length=150, strip=False)

    def validate(self, value):
        super().validate(value)
        if not value.isalpha() or not value[0].isupper():
            raise ValidationError("Enter one word using only letters, starting with a capital letter.")


class SignUpForm(BaseUserCreationForm):
    """Use Django's password handling and the model's exact username uniqueness."""

    display_name = DisplayNameField()

    class Meta(BaseUserCreationForm.Meta):
        model = User
        fields = ("username", "display_name")


class ProfileForm(forms.ModelForm):
    """Edit your own details.

    Only the fields listed in Meta can be changed, so a crafted request
    can't set things like is_staff.
    """

    display_name = DisplayNameField()

    class Meta:
        model = User
        fields = ("display_name", "username", "email")
        field_classes = {"username": UsernameField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].required = False
        if not self.initial.get("display_name"):
            self.initial["display_name"] = self.instance.first_name

    def clean_username(self):
        """Blank keeps the current username, because every account needs one to log in."""
        return self.cleaned_data["username"] or self.instance.username


class AppearanceForm(forms.ModelForm):
    """Save appearance choices. The model's rules reject anything out of range."""

    class Meta:
        model = User
        fields = ("color_mode", "font_size")


class ProfilePasswordForm(SetPasswordForm):
    """Django's set-password form with our wording for a mismatch.

    The owner chose not to ask for the current password here. The parent
    class runs the password validators and stores the new password hashed.
    """

    error_messages = {**SetPasswordForm.error_messages, "password_mismatch": "Passwords do not match."}


class DeleteAccountForm(forms.Form):
    password = forms.CharField(label="Current password", strip=False, widget=forms.PasswordInput)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not check_password(password, self.user.password):
            raise ValidationError("Your current password is incorrect.")
        return password
