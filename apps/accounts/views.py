"""Login, logout and password reset, built on Django's auth views.

Policies are applied in urls.py. Login/logout/failure/lockout audit entries come from the
signal receivers in signals.py; password-reset entries are written here.
"""

from django.contrib.auth import views as auth_views
from django.http import HttpResponse
from django.urls import reverse_lazy

from apps.core.audit import AuditAction, log_event

from .forms import EmailAuthenticationForm
from .models import User, normalize_email_address


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


class LogoutView(auth_views.LogoutView):
    """POST only (Django's LogoutView refuses GET with 405)."""

    next_page = reverse_lazy("accounts:login")


class PasswordResetView(auth_views.PasswordResetView):
    """Same response whether or not the email belongs to an account."""

    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/emails/password_reset_email.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def form_valid(self, form: auth_views.PasswordResetForm) -> HttpResponse:
        email = normalize_email_address(form.cleaned_data["email"])
        # Audit-only lookup: the response never depends on whether this finds anyone.
        user = User.objects.filter(email=email, is_active=True).first()
        log_event(AuditAction.RESET_REQUESTED, target=user, request=self.request)
        return super().form_valid(form)


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")

    def form_valid(self, form: auth_views.SetPasswordForm) -> HttpResponse:
        response = super().form_valid(form)
        log_event(
            AuditAction.RESET_COMPLETED,
            actor=form.user,
            target=form.user,
            request=self.request,
        )
        return response


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"
