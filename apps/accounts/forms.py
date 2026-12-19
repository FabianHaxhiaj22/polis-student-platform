from typing import Any

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _

from .models import User, normalize_email_address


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


class MFACodeForm(forms.Form):
    """A 6-digit code from the authenticator app."""

    code = forms.CharField(
        label=_("6-digit code from your authenticator app"),
        max_length=16,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}
        ),
    )

    def clean_code(self) -> str:
        return "".join(self.cleaned_data["code"].split())


class MFAVerifyForm(MFACodeForm):
    """The code page also takes a recovery code."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["code"].label = _("Code from your authenticator app, or a recovery code")
        self.fields["code"].widget.attrs["inputmode"] = "text"


class MFAResetForm(forms.Form):
    """Admin: whose two-step login to reset. `cleaned_data["user"]` is the target."""

    email = forms.EmailField(label=_("Email of the user"), max_length=254)
    confirm = forms.CharField(label=_("Type RESET to confirm"), max_length=16)

    def __init__(self, *args: Any, actor: User, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.actor = actor

    def clean_confirm(self) -> str:
        if self.cleaned_data["confirm"].strip() != "RESET":
            raise forms.ValidationError(_("Type RESET in capital letters."))
        return "RESET"

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        email = data.get("email")
        if email:
            user = User.objects.filter(email=normalize_email_address(email)).first()
            if user is None:
                self.add_error("email", _("No user has this email."))
            elif user.pk == self.actor.pk:
                self.add_error(
                    "email",
                    _("You can't reset your own account. Ask another admin or university IT."),
                )
            data["user"] = user
        return data
