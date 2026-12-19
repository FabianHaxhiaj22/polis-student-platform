"""Production: the Render demo and the on-premises Docker install.

Everything comes from environment variables. HTTPS ends at Caddy, Nginx or Render,
which forward requests to Gunicorn with X-Forwarded-Proto set.
"""

from typing import Any

from environ import Env

from .base import *  # noqa: F403
from .base import STORAGES, env

DEBUG = False
# Fail closed: a production install is real unless DEMO_MODE=True is set on purpose
# (local docker compose and the Render demo set it). Demo mode shows the DEMO badge and allows
# `create_demo_accounts`; `check --deploy` warns while it is on (apps/core/checks.py).
DEMO_MODE = env.bool("DEMO_MODE", default=False)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# Platform health checks reach the app over plain HTTP inside the network.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
# Start short (SECURITY.md); raise to a year once HTTPS is confirmed on the real host.
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
# W021 (HSTS preload off): preloading is a one-way commitment for the host's whole domain,
# so it is the university's decision, not a default.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

SESSION_COOKIE_SECURE = env.bool("DJANGO_SESSION_COOKIE_SECURE", default=True)
CSRF_COOKIE_SECURE = env.bool("DJANGO_CSRF_COOKIE_SECURE", default=True)

STORAGES = {
    **STORAGES,
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"


def default_mailer(environ: Env = env) -> dict[str, Any]:
    """SMTP by default (the university's mail server), configured from DJANGO_EMAIL_*.

    Other backends (for example the console backend on the Render demo or in local compose)
    get no OPTIONS: they refuse SMTP options such as host and port.
    """
    backend = environ("DJANGO_EMAIL_BACKEND", default=SMTP_BACKEND)
    if backend != SMTP_BACKEND:
        return {"BACKEND": backend}
    return {
        "BACKEND": backend,
        "OPTIONS": {
            "host": environ("DJANGO_EMAIL_HOST", default="localhost"),
            "port": environ.int("DJANGO_EMAIL_PORT", default=587),
            "username": environ("DJANGO_EMAIL_HOST_USER", default=""),
            "password": environ("DJANGO_EMAIL_HOST_PASSWORD", default=""),
            "use_tls": environ.bool("DJANGO_EMAIL_USE_TLS", default=True),
        },
    }


MAILERS = {"default": default_mailer()}
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", default="noreply@localhost")
