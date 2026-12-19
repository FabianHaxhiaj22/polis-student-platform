import logging

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.accounts.models import Role

from .permissions import login_required_view, public_view, role_required

logger = logging.getLogger(__name__)

DASHBOARD_FOR_ROLE = {
    Role.STUDENT: "core:student_dashboard",
    Role.PROFESSOR: "core:professor_dashboard",
    Role.ADMIN: "core:staff_dashboard",
}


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
    return render(request, "core/health.html", {"db_ok": db_ok}, status=status)


@login_required_view
@require_safe
def home(request: HttpRequest) -> HttpResponse:
    """Send each signed-in user to their own role's dashboard."""
    return redirect(DASHBOARD_FOR_ROLE[Role(request.user.role)])


# Placeholder dashboards (M1): they exist to prove role separation. Features arrive in M4-M7.


@role_required(Role.STUDENT)
@require_safe
def student_dashboard(request: HttpRequest) -> HttpResponse:
    return render(request, "dashboards/student.html")


@role_required(Role.PROFESSOR)
@require_safe
def professor_dashboard(request: HttpRequest) -> HttpResponse:
    return render(request, "dashboards/professor.html")


@role_required(Role.ADMIN)
@require_safe
def staff_dashboard(request: HttpRequest) -> HttpResponse:
    return render(request, "dashboards/staff.html")
