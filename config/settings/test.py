"""Test runs (pytest locally and in CI). Always Postgres, never SQLite."""

from .base import *  # noqa: F403

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]

# Fast hashing keeps the suite quick. Only ever used in tests.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # nosec B303
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}

WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True

# No seconds-long waits between TOTP tries in tests; one test turns it back on to check it.
OTP_TOTP_THROTTLE_FACTOR = 0
