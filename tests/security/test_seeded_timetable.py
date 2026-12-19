"""PLAN.md M4 done line: a seeded student sees only their own lessons (on the seeded data)."""

from datetime import date, timedelta
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.timetable.models import TimetableSlot

DEMO_PW = "demo-password-for-tests-only-91"  # gitleaks:allow


@pytest.mark.django_db
@override_settings(DEMO_MODE=True)
@time_machine.travel("2026-11-03 10:00:00+01:00", tick=False)  # a Tuesday in semester 1
def test_every_seeded_student_sees_exactly_their_own_lessons(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts", stdout=StringIO())
    call_command("seed_demo", stdout=StringIO())

    students = list(User.objects.filter(role="student").order_by("email")[:12])
    monday = date(2026, 11, 2)
    for student in students:
        expected = {
            slot.pk
            for slot in TimetableSlot.objects.filter(
                course__enrolments__student=student,
                valid_from__lte=monday,
                valid_to__gte=monday,
            )
        }
        client = Client()
        client.force_login(student)
        shown = {
            lesson.pk
            for entry in client.get(reverse("timetable:week")).context["days"]
            for lesson in entry.lessons
        }
        assert shown == expected, student.email
        assert shown, "a seeded student should have lessons"
        today_ids = {
            lesson.pk for lesson in client.get(reverse("timetable:today")).context["lessons"]
        }
        assert today_ids <= expected
        assert all(
            TimetableSlot.objects.get(pk=pk).weekday == (monday + timedelta(days=1)).weekday()
            for pk in today_ids
        )
