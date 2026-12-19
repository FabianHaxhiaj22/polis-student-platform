"""Today and week pages: filtering, dates and the HTMX fragment."""

from datetime import date, time

import pytest
import time_machine
from django.test import Client
from django.urls import reverse

from tests.factories import (
    CourseFactory,
    EnrolmentFactory,
    RoomFactory,
    TimetableSlotFactory,
)
from tests.helpers import login_with_mfa

MONDAY = "2026-11-02 10:00:00+01:00"  # a Monday inside the factory's validity window


def _lesson(student, code="CRS-A", **slot_kwargs):
    course = CourseFactory(code=code, title="Algorithms Alpha")
    EnrolmentFactory(student=student, course=course)
    return TimetableSlotFactory(course=course, **slot_kwargs)


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_today_shows_time_course_room_and_professor(client: Client, student) -> None:
    slot = _lesson(student, weekday=0, start=time(9, 0), end=time(10, 30))
    client.force_login(student)

    body = client.get(reverse("timetable:today")).content.decode()

    assert "09:00" in body
    assert "10:30" in body
    assert "CRS-A" in body
    assert "Algorithms Alpha" in body
    assert slot.room.code in body
    assert slot.course.professor.name in body
    assert reverse("campus:room", args=[slot.room.pk]) in body


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_today_ignores_other_weekdays_and_expired_slots(client: Client, student) -> None:
    _lesson(student, code="TUE1", weekday=1)  # Tuesday
    _lesson(student, code="OLD1", weekday=0, valid_from=date(2025, 1, 1), valid_to=date(2025, 6, 1))
    client.force_login(student)

    response = client.get(reverse("timetable:today"))

    assert "No lessons today" in response.content.decode()


@pytest.mark.django_db
@time_machine.travel("2026-11-01 23:30:00+00:00", tick=False)  # Sunday UTC, Monday in Tirane
def test_today_uses_the_tirane_date(client: Client, student) -> None:
    _lesson(student, weekday=0)
    client.force_login(student)

    assert "CRS-A" in client.get(reverse("timetable:today")).content.decode()


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_professor_sees_only_classes_they_teach(client: Client, professor, other_professor) -> None:
    mine = CourseFactory(code="MINE1", professor=professor)
    theirs = CourseFactory(code="THEIRS1", professor=other_professor)
    TimetableSlotFactory(course=mine, weekday=0)
    TimetableSlotFactory(course=theirs, weekday=0)
    login_with_mfa(client, professor)

    body = client.get(reverse("timetable:today")).content.decode()

    assert "MINE1" in body
    assert "THEIRS1" not in body


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_a_lesson_is_listed_once_even_with_many_enrolled_students(
    client: Client, professor
) -> None:
    course = CourseFactory(code="BIG1", professor=professor)
    TimetableSlotFactory(course=course, weekday=0)
    for _ in range(3):
        EnrolmentFactory(course=course)
    login_with_mfa(client, professor)

    assert client.get(reverse("timetable:today")).content.decode().count("BIG1 ·") == 1


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_week_shows_weekdays_and_adds_weekend_only_with_a_lesson(client: Client, student) -> None:
    _lesson(student, weekday=0)
    client.force_login(student)
    days = client.get(reverse("timetable:week")).context["days"]
    assert [d.day.weekday() for d in days] == [0, 1, 2, 3, 4]

    _lesson(student, code="SAT1", weekday=5)
    days = client.get(reverse("timetable:week")).context["days"]
    assert [d.day.weekday() for d in days] == [0, 1, 2, 3, 4, 5]


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_week_start_moves_to_that_weeks_monday(client: Client, student) -> None:
    client.force_login(student)

    context = client.get(reverse("timetable:week"), {"start": "2026-11-12"}).context

    assert context["monday"] == date(2026, 11, 9)
    assert context["previous_week"] == date(2026, 11, 2)
    assert context["next_week"] == date(2026, 11, 16)


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
@pytest.mark.parametrize("start", ["garbage", "2026-13-45", "1999-01-04", "2099-01-04", "<script>"])
def test_week_bad_or_far_start_falls_back_to_this_week(client: Client, student, start: str) -> None:
    client.force_login(student)

    response = client.get(reverse("timetable:week"), {"start": start})

    assert response.status_code == 200
    assert response.context["monday"] == date(2026, 11, 2)


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_htmx_request_gets_only_the_grid(client: Client, student) -> None:
    client.force_login(student)

    full = client.get(reverse("timetable:week")).content.decode()
    part = client.get(reverse("timetable:week"), headers={"HX-Request": "true"})

    assert "<html" in full
    assert "<html" not in part.content.decode()
    assert "Next week" in part.content.decode()
    assert "HX-Request" in part["Vary"]


@pytest.mark.django_db
def test_htmx_does_not_skip_the_permission_check(client: Client, admin_user) -> None:
    login_with_mfa(client, admin_user)

    response = client.get(reverse("timetable:week"), headers={"HX-Request": "true"})

    assert response.status_code == 403


@pytest.mark.django_db
def test_room_link_target_exists(client: Client, student) -> None:
    room = RoomFactory()
    client.force_login(student)
    assert client.get(reverse("campus:room", args=[room.pk])).status_code == 200
