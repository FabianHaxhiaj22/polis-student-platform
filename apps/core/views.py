import logging

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .permissions import public_view

logger = logging.getLogger(__name__)


def database_is_up() -> bool:
    """Return True if a trivial query succeeds on the default database."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.warning("Health check: database unreachable")
        return False
    return True


@public_view
@never_cache
@require_safe
def health(request: HttpRequest) -> HttpResponse:
    """Public liveness page for Docker, Render and people. Shows no user data.

    Public on purpose: it reveals only whether the app and database answer.
    """
    db_ok = database_is_up()
    status = 200 if db_ok else 503
    if request.method == "HEAD":
        # Uptime checks only need the status; a body on HEAD makes Gunicorn warn.
        return HttpResponse(status=status)
    return render(
        request,
        "core/health.html",
        {"db_ok": db_ok},
        status=status,
    )
