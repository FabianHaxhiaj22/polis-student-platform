from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _

from .models import normalize_email_address


class EmailAuthenticationForm(AuthenticationForm):
    """Login with email and password.

    The POST field stays named `username` (Django and django-axes expect that name);
    only the label, widget and normalisation change. The error message is Django's generic
    one, so it never reveals whether an account exists or is inactive.
    """

    username = forms.EmailField(
        label=_("Email"),
        max_length=254,
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )

    def clean_username(self) -> str:
        return normalize_email_address(self.cleaned_data["username"])
