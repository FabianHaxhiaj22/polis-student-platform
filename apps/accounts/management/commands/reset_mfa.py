"""Reset a user's two-step login and lift their locks, from the server's terminal.

    uv run python manage.py reset_mfa someone@university.example
    docker compose exec app python manage.py reset_mfa someone@university.example

For university IT, e.g. when the only admin lost their phone (the web page can't reset your own
account). Whoever can run this already controls the server.
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.accounts.mfa import reset_mfa
from apps.accounts.models import User, normalize_email_address

from .create_demo_accounts import os_user


class Command(BaseCommand):
    help = "Remove a user's authenticator and recovery codes, and lift their locks."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("email")
        parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation.")

    def handle(self, *args: Any, **options: Any) -> None:
        email = normalize_email_address(options["email"])
        user = User.objects.filter(email=email).first()
        if user is None:
            raise CommandError(f"No user has the email {email}.")
        if not options["yes"]:
            try:
                answer = input(f"Reset two-step login for {email}? Type yes: ")
            except EOFError:
                answer = ""
            if answer.strip().lower() != "yes":
                raise CommandError("Nothing changed. (Without a terminal, pass --yes.)")
        reset_mfa(user, actor=None, via="cli", extra={"os_user": os_user()})
        self.stdout.write(f"Two-step login reset for {email}.")
