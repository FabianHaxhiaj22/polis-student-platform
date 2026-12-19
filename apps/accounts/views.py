"""Login, logout and password reset, built on Django's auth views.

Policies are applied in urls.py. Login/logout/failure/lockout audit entries come from the
signal receivers in signals.py; password-reset entries are written here.
"""

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.core.audit import AuditAction, log_event

from . import mfa
from .forms import EmailAuthenticationForm, MFACodeForm, MFAResetForm, MFAVerifyForm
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


# --- MFA -----------------------------------------------------------------------------------
# Rules and side effects live in mfa.py. Policies (urls.py): setup and verify are
# mfa_pending_view (reachable before the MFA step), the overview is login_required_view.


def _redirect_keeping_query(url_name: str, request: HttpRequest) -> HttpResponse:
    """Redirect to another MFA step, keeping ?next=."""
    query = request.GET.urlencode()
    return redirect(reverse(url_name) + (f"?{query}" if query else ""))


@require_http_methods(["GET", "POST"])
@never_cache
def mfa_setup(request: HttpRequest) -> HttpResponse:
    user = request.user
    if mfa.confirmed_device(user) is not None:
        # Already set up: never offer a new secret to a session that hasn't entered a code,
        # or a stolen password would be enough to replace the user's authenticator.
        if mfa.is_verified(user):
            return redirect("accounts:mfa")
        return _redirect_keeping_query("accounts:mfa_verify", request)
    device = mfa.pending_device(request)
    form = MFACodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if mfa.confirm_setup(request, device, form.cleaned_data["code"]):
            codes = mfa.issue_recovery_codes(user, actor=user, reason="setup", request=request)
            return _show_recovery_codes(request, codes, _("Two-step login is on."))
        form.add_error(
            "code", _("That code didn't match. Check the time on your phone and try again.")
        )
    return render(
        request,
        "accounts/mfa_setup.html",
        {
            "form": form,
            "qr_code": mfa.qr_code_data_uri(device),
            "secret": mfa.secret_for_display(device),
            "next": request.GET.get("next", ""),
            "required": mfa.mfa_required(user),
        },
    )


@require_http_methods(["GET", "POST"])
@never_cache
def mfa_verify(request: HttpRequest) -> HttpResponse:
    user = request.user
    if mfa.is_verified(user):
        return redirect(mfa.safe_next(request))
    device = mfa.confirmed_device(user)
    if device is None:
        if mfa.mfa_required(user):
            return _redirect_keeping_query("accounts:mfa_setup", request)
        return redirect(mfa.safe_next(request))
    if mfa.locked_until(device) is not None:
        logout(request)
        return render(request, "accounts/mfa_locked.html", status=429)
    form = MFAVerifyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        result = mfa.verify_code(request, device, form.cleaned_data["code"])
        if result is mfa.VerifyResult.OK:
            return redirect(mfa.safe_next(request))
        if result is mfa.VerifyResult.LOCKED:
            return render(request, "accounts/mfa_locked.html", status=429)
        if result is mfa.VerifyResult.THROTTLED:
            form.add_error("code", _("Too many tries. Wait a few seconds, then try again."))
        else:
            form.add_error("code", _("That code didn't match. Try the newest code in your app."))
    return render(
        request, "accounts/mfa_verify.html", {"form": form, "next": request.GET.get("next", "")}
    )


@require_safe
def mfa_overview(request: HttpRequest) -> HttpResponse:
    user = request.user
    return render(
        request,
        "accounts/mfa_overview.html",
        {
            "enabled": mfa.confirmed_device(user) is not None,
            "required": mfa.mfa_required(user),
            "remaining_codes": mfa.remaining_recovery_codes(user),
        },
    )


@require_http_methods(["GET", "POST"])
@never_cache
def mfa_recovery_codes(request: HttpRequest) -> HttpResponse:
    """New recovery codes, after a fresh code from the authenticator app (not a recovery code,
    so a leaked recovery code can't be turned into ten)."""
    device = mfa.confirmed_device(request.user)
    if device is None:
        return redirect("accounts:mfa_setup")
    form = MFACodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        result = mfa.verify_code(request, device, form.cleaned_data["code"], allow_recovery=False)
        if result is mfa.VerifyResult.OK:
            user = request.user
            codes = mfa.issue_recovery_codes(
                user, actor=user, reason="regenerated", request=request
            )
            return _show_recovery_codes(
                request, codes, _("Your old recovery codes no longer work.")
            )
        if result is mfa.VerifyResult.LOCKED:
            return render(request, "accounts/mfa_locked.html", status=429)
        if result is mfa.VerifyResult.THROTTLED:
            form.add_error("code", _("Too many tries. Wait a few seconds, then try again."))
        else:
            form.add_error("code", _("That code didn't match. Try the newest code in your app."))
    return render(request, "accounts/mfa_recovery_codes_form.html", {"form": form})


@require_http_methods(["GET", "POST"])
@never_cache
def mfa_reset(request: HttpRequest) -> HttpResponse:
    """Admin only (see staff_urls.py): reset another user's two-step login and lift locks."""
    form = MFAResetForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        target = form.cleaned_data["user"]
        mfa.reset_mfa(target, actor=request.user, via="web", request=request)
        messages.success(
            request, _("Two-step login was reset for %(email)s.") % {"email": target.email}
        )
        return redirect("account_admin:mfa_reset")
    return render(request, "accounts/mfa_reset.html", {"form": form})


def _show_recovery_codes(request: HttpRequest, codes: list[str], notice: str) -> HttpResponse:
    """The only time the plain codes are shown. Rendered straight from the POST, never stored
    in the session, and never cached."""
    response = render(
        request,
        "accounts/mfa_recovery_codes.html",
        {"codes": codes, "notice": notice, "next": mfa.safe_next(request)},
    )
    add_never_cache_headers(response)
    return response
