from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self) -> None:
        # Connects the audit receivers for login, logout, failed login and lockout.
        from . import signals  # noqa: F401
