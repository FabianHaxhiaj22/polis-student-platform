"""Audit receivers for authentication events."""

from typing import Any

from axes.signals import user_locked_out
from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver
from django.http import HttpRequest
from django.utils import timezone

from apps.core.audit import AuditAction, client_ip, log_event
from apps.core.models import AuditLog

from .models import User, normalize_email_address


def _existing_user(email: str | None) -> User | None:
    """Return the account behind a typed email, if any.

    Only its id goes into the audit row. The typed text itself is never stored, because
    people sometimes type their password into the email field.
    """
    if not email:
        return None
    return User.objects.filter(email=normalize_email_address(email)).first()


@receiver(user_logged_in, dispatch_uid="audit_login")
def audit_login(sender: Any, request: HttpRequest | None, user: User, **kwargs: Any) -> None:
    log_event(AuditAction.LOGIN, actor=user, target=user, request=request)


@receiver(user_logged_out, dispatch_uid="audit_logout")
def audit_logout(
    sender: Any, request: HttpRequest | None, user: User | None, **kwargs: Any
) -> None:
    if user is None:  # logging out an already-expired session
        return
    log_event(AuditAction.LOGOUT, actor=user, target=user, request=request)


@receiver(user_login_failed, dispatch_uid="audit_login_failed")
def audit_login_failed(
    sender: Any,
    credentials: dict[str, Any],
    request: HttpRequest | None = None,
    **kwargs: Any,
) -> None:
    log_event(
        AuditAction.LOGIN_FAILED,
        target=_existing_user(credentials.get("username")),
        request=request,
    )


@receiver(user_locked_out, dispatch_uid="audit_lockout")
def audit_lockout(
    sender: Any, request: HttpRequest, username: str | None = None, **kwargs: Any
) -> None:
    """One LOCKOUT entry per lockout. Axes also sends this signal for every attempt refused
    during the lockout, which would flood the insert-only table."""
    target = _existing_user(username)
    rows = AuditLog.objects.filter(target_id=str(target.pk) if target else "")
    since = timezone.now() - settings.AXES_COOLOFF_TIME
    if target is not None:  # an admin reset ends the lockout, so the next one is a new one
        last_reset = (
            rows.filter(action=AuditAction.MFA_RESET, target_type=target._meta.label_lower)
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        since = max(since, last_reset or since)
    already_logged = rows.filter(
        action=AuditAction.LOCKOUT, ip=client_ip(request), created_at__gt=since
    ).exists()
    if not already_logged:
        log_event(AuditAction.LOCKOUT, target=target, request=request)
