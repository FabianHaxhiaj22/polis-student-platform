"""Production settings that only show up when the app runs in Docker or on a server."""

import pytest
from django.utils.module_loading import import_string
from environ import Env

from config.settings.production import SMTP_BACKEND, default_mailer

CONSOLE = "django.core.mail.backends.console.EmailBackend"


def build(config: dict[str, object]) -> object:
    backend = import_string(str(config["BACKEND"]))
    return backend(alias="default", **config.get("OPTIONS", {}))  # type: ignore[arg-type]


def test_smtp_is_the_default_with_options_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DJANGO_EMAIL_BACKEND", raising=False)
    monkeypatch.setenv("DJANGO_EMAIL_HOST", "smtp.polis-test.example")
    monkeypatch.setenv("DJANGO_EMAIL_PORT", "2525")

    config = default_mailer(Env())

    assert config["BACKEND"] == SMTP_BACKEND
    connection = build(config)
    assert (connection.host, connection.port) == ("smtp.polis-test.example", 2525)  # type: ignore[attr-defined]


def test_console_backend_gets_no_smtp_options(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_EMAIL_BACKEND", CONSOLE)
    monkeypatch.setenv("DJANGO_EMAIL_HOST", "ignored.polis-test.example")

    config = default_mailer(Env())

    assert config == {"BACKEND": CONSOLE}
    build(config)  # raised InvalidMailer before the fix
