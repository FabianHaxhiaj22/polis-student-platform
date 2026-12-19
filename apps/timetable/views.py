from datetime import date, timedelta

from django import forms
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.accounts.models import Role
from apps.core.http import wants_fragment
from apps.core.permissions import role_required

from . import services

MAX_WEEKS_AWAY = 53


class WeekForm(forms.Form):
    start = forms.DateField(required=False)


def week_to_show(request: HttpRequest, today: date) -> date:
    """The Monday asked for with ?start=, or this week's when it is missing or out of range."""
    form = WeekForm(request.GET)
    asked = form.cleaned_data.get("start") if form.is_valid() else None
    if asked is None or abs((asked - today).days) > MAX_WEEKS_AWAY * 7:
        return services.monday_of(today)
    return services.monday_of(asked)


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def today(request: HttpRequest) -> HttpResponse:
    day = timezone.localdate()
    context = {"day": day, "lessons": services.lessons_on(request.user, day)}
    return render(request, "timetable/today.html", context)


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def week(request: HttpRequest) -> HttpResponse:
    today_ = timezone.localdate()
    monday, days = services.week_of(request.user, week_to_show(request, today_))
    context = {
        "monday": monday,
        "days": days,
        "today": today_,
        "previous_week": monday - timedelta(weeks=1),
        "next_week": monday + timedelta(weeks=1),
        "is_current_week": monday == services.monday_of(today_),
    }
    fragment = wants_fragment(request)
    template = "timetable/partials/week_grid.html" if fragment else "timetable/week.html"
    response = render(request, template, context)
    response["Vary"] = "HX-Request, HX-Boosted, HX-History-Restore-Request"
    return response
