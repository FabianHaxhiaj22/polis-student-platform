"""Callables that django-axes uses (see AXES_* in config/settings/base.py)."""

from typing import Any

from django.http import HttpRequest

from .models import normalize_email_address


def axes_username(request: HttpRequest, credentials: dict[str, Any] | None) -> str:
    """Count failures per normalised email, so `Ana@X` and `ana@x` share one counter."""
    source = credentials if credentials else request.POST
    return normalize_email_address(str(source.get("username", "")))
