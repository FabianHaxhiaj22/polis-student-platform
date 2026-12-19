"""Create or refresh the three synthetic demo accounts used for manual browser testing.

    DEMO_PASSWORD='<choose one>' uv run python manage.py create_demo_accounts
    docker compose exec -e DEMO_PASSWORD='<choose one>' app python manage.py create_demo_accounts

The professor and admin accounts also get two-step login: the authenticator secret and the
recovery codes are printed once. Set DEMO_TOTP_SECRET (base32) to choose the secret, and pass
--reset-mfa to replace an authenticator the account already has (this also lifts its locks).

An account an admin deactivated stays deactivated (and untouched) unless --reactivate is given.

The password comes only from the DEMO_PASSWORD environment variable, never from the repo.
Runs only when DEMO_MODE is on. Production settings default it to off, so a real install has
to opt in on purpose before this command does anything.
"""

import base64
import getpass
import os
from typing import Any

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.mfa import (
    MFA_REQUIRED_ROLES,
    confirmed_device,
    enroll_device,
    issue_recovery_codes,
    reset_mfa,
)
from apps.accounts.models import Role, User
from apps.core.audit import AuditAction, log_event

DEMO_ACCOUNTS = (
    ("student@polis-demo.example", "DEMO Student", Role.STUDENT),
    ("professor@polis-demo.example", "DEMO Professor", Role.PROFESSOR),
    ("admin@polis-demo.example", "DEMO Admin", Role.ADMIN),
)


def os_user() -> str:
    """Who ran the command, for the audit row (the OS account, not a platform user)."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "unknown"


MIN_SECRET_BYTES = 16  # 128 bits
MAX_SECRET_BYTES = 40  # TOTPDevice.key holds 80 hex characters


def _demo_key() -> str | None:
    """DEMO_TOTP_SECRET as django-otp's hex key, or None to make a random one."""
    secret = os.environ.get("DEMO_TOTP_SECRET", "").replace(" ", "").upper().rstrip("=")
    if not secret:
        return None
    try:
        raw = base64.b32decode(secret + "=" * (-len(secret) % 8))
    except ValueError as error:  # binascii.Error, or non-ASCII input
        raise CommandError("DEMO_TOTP_SECRET is not valid base32.") from error
    if len(raw) < MIN_SECRET_BYTES:
        raise CommandError("DEMO_TOTP_SECRET is too short: use at least 26 base32 characters.")
    if len(raw) > MAX_SECRET_BYTES:
        raise CommandError("DEMO_TOTP_SECRET is too long: use at most 64 base32 characters.")
    return raw.hex()


def _secret(device: TOTPDevice) -> str:
    return base64.b32encode(device.bin_key).decode().rstrip("=")


class Command(BaseCommand):
    help = "Create or refresh the student, professor and admin demo accounts (DEMO_MODE only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--reactivate",
            action="store_true",
            help="Also turn back on demo accounts that an admin deactivated.",
        )
        parser.add_argument(
            "--reset-mfa",
            action="store_true",
            help="Replace the professor's and admin's authenticator; switch the student's off.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEMO_MODE:
            raise CommandError("Refused: DEMO_MODE is off, so this isn't a demo install.")
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("Set the DEMO_PASSWORD environment variable first.")
        for email, name, role in DEMO_ACCOUNTS:
            try:
                # With a user, so the similarity validator compares against email and name.
                validate_password(password, User(email=email, name=name, role=role))
            except ValidationError as error:
                raise CommandError(
                    f"DEMO_PASSWORD is too weak for {email}: " + " ".join(error.messages)
                ) from error
        key = _demo_key()
        enrolled: list[str] = []  # printed only after the transaction commits
        source = {"source": "create_demo_accounts", "os_user": os_user()}

        with transaction.atomic():
            for email, name, role in DEMO_ACCOUNTS:
                user = User.objects.filter(email=email).first()
                if user is None:
                    user = User.objects.create_user(email, name, password, role=role)
                    log_event(
                        AuditAction.USER_CREATED,
                        target=user,
                        after={"role": role.value, **source},
                    )
                    state = "created"
                elif not user.is_active and not options["reactivate"]:
                    self.stderr.write(
                        f"skipped: {email} is deactivated (pass --reactivate to turn it back on)"
                    )
                    continue
                else:
                    wanted = {"name": name, "role": role.value, "is_active": True}
                    before = {
                        field: getattr(user, field)
                        for field, value in wanted.items()
                        if getattr(user, field) != value
                    }
                    for field, value in wanted.items():
                        setattr(user, field, value)
                    user.set_password(password)
                    user.save()
                    log_event(
                        AuditAction.USER_UPDATED,
                        target=user,
                        before=before,
                        after={
                            **{field: wanted[field] for field in before},
                            "credentials_reset": True,
                            **source,
                        },
                    )
                    state = "updated"
                self.stdout.write(f"{state}: {email} ({role.label})")
                # The student is only reset if a visitor switched two-step login on.
                reset = (
                    options["reset_mfa"]
                    and state == "updated"
                    and (
                        role in MFA_REQUIRED_ROLES or TOTPDevice.objects.filter(user=user).exists()
                    )
                )
                if reset:
                    reset_mfa(user, actor=None, via="cli", extra=source)
                if role not in MFA_REQUIRED_ROLES:
                    continue
                if not reset and confirmed_device(user) is not None:
                    self.stdout.write("  two-step login already set up (--reset-mfa replaces it)")
                    continue
                device = enroll_device(user, key)
                codes = issue_recovery_codes(user, actor=None, reason="demo")
                enrolled.append(
                    f"\n{email}\n  authenticator secret: {_secret(device)}\n"
                    f"  {device.config_url}\n  recovery codes: {' '.join(codes)}"
                )

        if enrolled:
            self.stdout.write("\nShown only now. Add each secret to an authenticator app:")
            self.stdout.write("\n".join(enrolled))
