"""Create or refresh the three synthetic demo accounts used for manual browser testing.

    DEMO_PASSWORD='<choose one>' uv run python manage.py create_demo_accounts
    docker compose exec -e DEMO_PASSWORD='<choose one>' app python manage.py create_demo_accounts

The password comes only from the DEMO_PASSWORD environment variable, never from the repo.
Runs only when DEMO_MODE is on, so it can't plant known logins on a real university install.
"""

import os
from typing import Any

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User
from apps.core.audit import AuditAction, log_event

DEMO_ACCOUNTS = (
    ("student@polis-demo.example", "DEMO Student", Role.STUDENT),
    ("professor@polis-demo.example", "DEMO Professor", Role.PROFESSOR),
    ("admin@polis-demo.example", "DEMO Admin", Role.ADMIN),
)


class Command(BaseCommand):
    help = "Create or refresh the student, professor and admin demo accounts (DEMO_MODE only)."

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEMO_MODE:
            raise CommandError("Refused: DEMO_MODE is off, so this isn't a demo install.")
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("Set the DEMO_PASSWORD environment variable first.")
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("DEMO_PASSWORD is too weak: " + " ".join(error.messages)) from error

        with transaction.atomic():
            for email, name, role in DEMO_ACCOUNTS:
                user = User.objects.filter(email=email).first()
                if user is None:
                    user = User.objects.create_user(email, name, password, role=role)
                    log_event(AuditAction.USER_CREATED, target=user, after={"role": role.value})
                    state = "created"
                else:
                    before = {"role": user.role, "is_active": user.is_active}
                    user.name, user.role, user.is_active = name, role, True
                    user.set_password(password)
                    user.save()
                    log_event(
                        AuditAction.USER_UPDATED,
                        target=user,
                        before=before,
                        after={"role": role.value, "is_active": True, "credentials_reset": True},
                    )
                    state = "updated"
                self.stdout.write(f"{state}: {email} ({role.label})")
