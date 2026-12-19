"""Multi-factor authentication (TOTP) rules and actions. Views stay thin and call these.

- Professors and admins must use MFA; students may switch it on (then it is required for them
  too). `mfa_redirect` is called by the permission helper for every non-exempt view, so no page
  can forget the check.
- A user is "verified" once a TOTP code was accepted in this session (django-otp stores the
  device id in the session; `request.user.is_verified()` comes from its OTPMiddleware).
- Wrong codes: django-otp throttles each device (1, 2, 4 ... seconds). After
  settings.MFA_LOCK_FAILURES wrong codes in a row the session ends and MFA is locked. Each
  lock is an `mfa.locked` row in the insert-only audit log; the lock length doubles with every
  lock in the last 24 hours (15, 30, 60 minutes ... up to MFA_LOCK_MAX), so guessing slows
  down fast while one typo after a lock never locks again. The count lives on the device and
  the locks in the audit log, so logging in again resets neither.
- Recovery codes: RECOVERY_CODE_COUNT one-time codes, made at setup and on request, shown once
  and stored only as SHA-256 hashes. They work on the code page in place of a TOTP code and
  count towards the same lock.
- Reset: an admin (web page or `reset_mfa` command) can remove a user's authenticator and
  recovery codes. This also lifts the MFA lock (locks older than the newest `mfa.reset` row no
  longer count) and the password lockout.
"""

import base64
import hashlib
import io
import secrets
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

import qrcode
import qrcode.image.svg
from axes.utils import reset as reset_axes
from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import resolve_url
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.core.audit import AuditAction, log_event
from apps.core.models import AuditLog

from .models import RecoveryCode, Role, User, normalize_email_address

MFA_REQUIRED_ROLES = frozenset({Role.PROFESSOR, Role.ADMIN})
LOCK_HISTORY = timedelta(hours=24)  # locks counted for the doubling lock length
DEVICE_NAME = "authenticator"
SETUP_DEVICE_SESSION_KEY = "mfa_setup_device_id"
RECOVERY_CODE_COUNT = 10
# 32 letters and digits without look-alikes (no 0/O, 1/I): 10 characters = 50 random bits.
RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RECOVERY_CODE_LENGTH = 10


class VerifyResult(StrEnum):
    OK = "ok"
    WRONG = "wrong"
    THROTTLED = "throttled"  # django-otp's short wait between tries; nothing was checked
    LOCKED = "locked"


def mfa_required(user: User) -> bool:
    return user.role in MFA_REQUIRED_ROLES or user.mfa_enabled


def is_verified(user: Any) -> bool:  # Any: a User or AnonymousUser wrapped by OTPMiddleware
    check = getattr(user, "is_verified", None)
    return bool(check is not None and check())


def confirmed_device(user: User) -> TOTPDevice | None:
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


def mfa_redirect(request: HttpRequest) -> HttpResponse | None:
    """Where a signed-in user who still owes an MFA step must go, or None if they're done."""
    user = request.user
    if not mfa_required(user) or is_verified(user):
        return None
    step = "accounts:mfa_verify" if confirmed_device(user) else "accounts:mfa_setup"
    return redirect_to_login(request.get_full_path(), login_url=reverse(step))


def safe_next(request: HttpRequest) -> str:
    """The ?next= target if it stays on this site, else the default landing page."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return resolve_url(settings.LOGIN_REDIRECT_URL)


# --- Setup -------------------------------------------------------------------------------


def pending_device(request: HttpRequest) -> TOTPDevice:
    """This session's not-yet-confirmed device, whose secret the setup page shows.

    The secret belongs to one session: reloads in that session keep it, but a session that
    starts setup gets a fresh secret and removes every other unconfirmed one. So someone who
    only has the password can't copy a secret and wait for the real user to confirm it."""
    user = request.user
    device_id = request.session.get(SETUP_DEVICE_SESSION_KEY)
    if device_id is not None:
        device = TOTPDevice.objects.filter(pk=device_id, user=user, confirmed=False).first()
        if device is not None:
            return device
    with transaction.atomic():
        TOTPDevice.objects.filter(user=user, confirmed=False).delete()
        device = TOTPDevice.objects.create(user=user, name=DEVICE_NAME, confirmed=False)
    request.session[SETUP_DEVICE_SESSION_KEY] = device.pk
    return device


def secret_for_display(device: TOTPDevice) -> str:
    """The secret in base32, in groups of four, for typing into an app by hand."""
    secret = base64.b32encode(device.bin_key).decode().rstrip("=")
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


def qr_code_data_uri(device: TOTPDevice) -> str:
    """The otpauth:// link as an SVG QR code, drawn here (no outside service) as a data URI."""
    image = qrcode.make(device.config_url, image_factory=qrcode.image.svg.SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode()


def confirm_setup(request: HttpRequest, device: TOTPDevice, code: str) -> bool:
    """Turn MFA on if `code` matches the pending device; the session counts as verified."""
    user = request.user
    with transaction.atomic():
        # Row lock: two requests can't both use one code or both confirm.
        device = TOTPDevice.objects.select_for_update().filter(pk=device.pk).first()
        if device is None or device.confirmed or device.user_id != user.pk:
            return False
        if not device.verify_token(code):
            return False
        request.session.pop(SETUP_DEVICE_SESSION_KEY, None)
        TOTPDevice.objects.filter(user=user).exclude(pk=device.pk).delete()
        device.confirmed = True
        device.save(update_fields=["confirmed"])
        user.mfa_enabled = True
        user.save(update_fields=["mfa_enabled"])
        _mark_verified(request, device)
        log_event(AuditAction.MFA_ENABLED, actor=user, target=user, request=request)
    return True


# --- Recovery codes ------------------------------------------------------------------------


def _normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def _hash_recovery_code(code: str) -> str:
    return hashlib.sha256(_normalize_recovery_code(code).encode()).hexdigest()


def issue_recovery_codes(
    user: User, *, actor: User | None, reason: str, request: HttpRequest | None = None
) -> list[str]:
    """Replace a user's recovery codes with new ones; return them for showing once.

    The plain codes are never stored or logged, only their hashes."""
    half = RECOVERY_CODE_LENGTH // 2
    codes = []
    while len(codes) < RECOVERY_CODE_COUNT:
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_CODE_LENGTH))
        code = f"{raw[:half]}-{raw[half:]}"
        if code not in codes:
            codes.append(code)
    with transaction.atomic():
        RecoveryCode.objects.filter(user=user).delete()
        RecoveryCode.objects.bulk_create(
            RecoveryCode(user=user, code_hash=_hash_recovery_code(code)) for code in codes
        )
        log_event(
            AuditAction.RECOVERY_CODES_CREATED,
            actor=actor,
            target=user,
            after={"reason": reason, "count": len(codes)},
            request=request,
        )
    return codes


def remaining_recovery_codes(user: User) -> int:
    return RecoveryCode.objects.filter(user=user, used_at__isnull=True).count()


def _use_recovery_code(user: User, code: str) -> bool:
    """Spend one unused code. The conditional UPDATE makes a code work only once, even for two
    requests at the same moment."""
    spent = RecoveryCode.objects.filter(
        user=user, code_hash=_hash_recovery_code(code), used_at__isnull=True
    ).update(used_at=timezone.now())
    return spent == 1


# --- Reset and demo enrolment -------------------------------------------------------------


def reset_mfa(
    target: User,
    *,
    actor: User | None,
    via: str,
    request: HttpRequest | None = None,
    extra: dict[str, str] | None = None,
) -> None:
    """Remove the target's authenticator and recovery codes and lift their locks.

    The caller decides who may do this (admin page, `reset_mfa` command). Users whose role
    requires MFA must set it up again before they reach any page."""
    with transaction.atomic():
        TOTPDevice.objects.filter(user=target).delete()
        RecoveryCode.objects.filter(user=target).delete()
        target.mfa_enabled = False
        target.save(update_fields=["mfa_enabled"])
        cleared = reset_axes(username=normalize_email_address(target.email))
        log_event(  # this row also ends any running MFA lock (see locked_until)
            AuditAction.MFA_RESET,
            actor=actor,
            target=target,
            after={"via": via, "password_failures_cleared": cleared, **(extra or {})},
            request=request,
        )


def enroll_device(user: User, key: str | None = None) -> TOTPDevice:
    """Give a user a confirmed authenticator without the setup page.

    Only for `create_demo_accounts`: a real user's secret must never pass through an admin."""
    with transaction.atomic():
        TOTPDevice.objects.filter(user=user).delete()
        extra = {"key": key} if key else {}
        device = TOTPDevice.objects.create(user=user, name=DEVICE_NAME, confirmed=True, **extra)
        user.mfa_enabled = True
        user.save(update_fields=["mfa_enabled"])
        log_event(AuditAction.MFA_ENABLED, target=user, after={"source": "enroll_device"})
    return device


# --- Verify ------------------------------------------------------------------------------


def _now() -> datetime:
    return timezone.now()  # one place for tests to move the clock


def locked_until(device: TOTPDevice) -> datetime | None:
    """When the user's MFA lock ends, or None if it isn't locked.

    The newest lock's length is fixed when it starts: it counts the locks in the LOCK_HISTORY
    before it (itself included), so older locks ageing out can't shorten a running lock."""
    now = _now()
    # Far enough back to see the newest lock while it can still be running, plus its history.
    oldest_relevant = now - settings.MFA_LOCK_MAX - LOCK_HISTORY
    rows = AuditLog.objects.filter(
        target_type=User._meta.label_lower, target_id=str(device.user_id)
    )
    last_reset = (
        rows.filter(action=str(AuditAction.MFA_RESET))
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    if last_reset is not None:  # an admin reset wipes the lock history before it
        rows = rows.filter(created_at__gt=last_reset)
    locks = list(
        rows.filter(action=str(AuditAction.MFA_LOCKED), created_at__gte=oldest_relevant)
        .order_by("-created_at")
        .values_list("created_at", flat=True)[:32]  # past the cap, more rows change nothing
    )
    if not locks:
        return None
    newest = locks[0]
    earlier = sum(1 for created in locks if created >= newest - LOCK_HISTORY)
    length = min(settings.MFA_LOCK_TIME * 2 ** (earlier - 1), settings.MFA_LOCK_MAX)
    until = newest + length
    return until if until > now else None


def verify_code(
    request: HttpRequest, device: TOTPDevice, code: str, *, allow_recovery: bool = True
) -> VerifyResult:
    """Check a TOTP code (or, if allowed, a recovery code) for the signed-in user. On the
    failure that reaches the limit, the lock is audited and the session ends (the caller shows
    the locked page)."""
    with transaction.atomic():
        # Row lock on the device: parallel requests are checked one after another, so the
        # throttle, the failure count and single-use codes hold exactly.
        locked = TOTPDevice.objects.select_for_update().filter(pk=device.pk).first()
        if locked is None:  # reset by an admin meanwhile; the next request goes to setup
            return VerifyResult.WRONG
        return _verify_locked_device(request, locked, code, allow_recovery)


def _verify_locked_device(
    request: HttpRequest, device: TOTPDevice, code: str, allow_recovery: bool
) -> VerifyResult:
    user = request.user
    if locked_until(device) is not None:
        logout(request)
        return VerifyResult.LOCKED
    allowed, _ = device.verify_is_allowed()
    if not allowed:
        return VerifyResult.THROTTLED
    is_totp = code.isdigit() and len(code) == device.digits
    if is_totp:
        verified = device.verify_token(code)  # refuses a used code (last_t); counts failures
    elif allow_recovery and _use_recovery_code(user, code):
        device.throttle_reset(commit=True)
        _mark_verified(request, device)
        log_event(
            AuditAction.RECOVERY_CODE_USED,
            actor=user,
            target=user,
            after={"remaining": remaining_recovery_codes(user)},
            request=request,
        )
        return VerifyResult.OK
    else:
        device.throttle_increment(commit=True)
        verified = False
    if verified:
        _mark_verified(request, device)
        log_event(AuditAction.MFA_VERIFIED, actor=user, target=user, request=request)
        return VerifyResult.OK
    device.refresh_from_db(fields=["throttling_failure_count", "throttling_failure_timestamp"])
    failures = device.throttling_failure_count
    log_event(
        AuditAction.MFA_FAILED,
        actor=user,
        target=user,
        after={"failures": failures},
        request=request,
    )
    if failures >= settings.MFA_LOCK_FAILURES:
        log_event(  # this row is the lock (see locked_until)
            AuditAction.MFA_LOCKED,
            actor=user,
            target=user,
            after={"failures": failures},
            request=request,
        )
        # Fresh count for after the lock, so django-otp's doubling wait stays short.
        device.throttle_reset(commit=True)
        logout(request)
        return VerifyResult.LOCKED
    return VerifyResult.WRONG


def _mark_verified(request: HttpRequest, device: TOTPDevice) -> None:
    otp_login(request, device)
    # New session key at the new privilege level, as at password login.
    request.session.cycle_key()
