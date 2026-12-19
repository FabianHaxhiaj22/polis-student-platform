"""Create or refresh the three synthetic demo accounts used for manual browser testing.

    DEMO_PASSWORD='<choose one>' uv run python manage.py create_demo_accounts
    docker compose exec -e DEMO_PASSWORD='<choose one>' app python manage.py create_demo_accounts

An account an admin deactivated stays deactivated (and untouched) unless --reactivate is given.

The password comes only from the DEMO_PASSWORD environment variable, never from the repo.
Runs only when DEMO_MODE is on. Production settings default it to off, so a real install has
to opt in on purpose before this command does anything.
"""

import getpass
import os
from typing import Any

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.accounts.models import Role, User
from apps.core.audit import AuditAction, log_event

DEMO_ACCOUNTS = (
    ("student@polis-demo.example", "DEMO Student", Role.STUDENT),
    ("professor@polis-demo.example", "DEMO Professor", Role.PROFESSOR),
    ("admin@polis-demo.example", "DEMO Admin", Role.ADMIN),
)


def _os_user() -> str:
    """Who ran the command, for the audit row (the OS account, not a platform user)."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "unknown"


class Command(BaseCommand):
    help = "Create or refresh the student, professor and admin demo accounts (DEMO_MODE only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--reactivate",
            action="store_true",
            help="Also turn back on demo accounts that an admin deactivated.",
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
        source = {"source": "create_demo_accounts", "os_user": _os_user()}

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
