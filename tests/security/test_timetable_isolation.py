"""A student (or professor) never sees someone else's lessons, on any timetable page."""

from datetime import time

import pytest
import time_machine
from django.test import Client
from django.urls import reverse

from tests.factories import (
    BuildingFactory,
    CourseFactory,
    EnrolmentFactory,
    ProgrammeFactory,
    RoomFactory,
    StudentFactory,
    TimetableSlotFactory,
)
from tests.helpers import login_with_mfa

MONDAY = "2026-11-02 10:00:00+01:00"


@pytest.fixture
def two_programmes(student, other_student, professor, other_professor):
    """Student A and B each take one course, in different rooms, taught by different people."""
    secret_building = BuildingFactory(name="Secret Wing B")
    data = {}
    for key, user, prof, code, title, room_code, building in (
        (
            "a",
            student,
            professor,
            "AAA101",
            "Alpha Studies",
            "ROOM-A",
            BuildingFactory(name="Wing A"),
        ),
        ("b", other_student, other_professor, "BBB202", "Beta Seminar", "ROOM-B", secret_building),
    ):
        course = CourseFactory(
            code=code, title=title, professor=prof, programme=ProgrammeFactory(name=f"Prog {key}")
        )
        EnrolmentFactory(student=user, course=course)
        room = RoomFactory(code=room_code, building=building)
        TimetableSlotFactory(course=course, room=room, weekday=0, start=time(9, 0), end=time(10, 0))
        data[key] = {"code": code, "title": title, "room": room_code, "building": building.name}
    return data


def _pages(client: Client) -> list[str]:
    bodies = []
    for url in (
        reverse("timetable:today"),
        reverse("timetable:week"),
        reverse("timetable:week") + "?start=2026-11-02",
        reverse("timetable:week") + "?start=2026-11-09",
    ):
        for headers in ({}, {"HX-Request": "true"}):
            bodies.append(client.get(url, headers=headers).content.decode())
    return bodies


def _assert_only(bodies: list[str], mine: dict[str, str], theirs: dict[str, str]) -> None:
    for body in bodies:
        for value in theirs.values():
            assert value not in body
    assert any(mine["code"] in body and mine["title"] in body for body in bodies)


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_a_student_never_sees_another_students_lessons(
    client: Client, student, other_student, two_programmes
) -> None:
    client.force_login(student)
    _assert_only(_pages(client), two_programmes["a"], two_programmes["b"])

    other = Client()
    other.force_login(other_student)
    _assert_only(_pages(other), two_programmes["b"], two_programmes["a"])


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_a_professor_never_sees_another_professors_classes(
    client: Client, professor, other_professor, two_programmes
) -> None:
    login_with_mfa(client, professor)
    _assert_only(_pages(client), two_programmes["a"], two_programmes["b"])

    other = Client()
    login_with_mfa(other, other_professor)
    _assert_only(_pages(other), two_programmes["b"], two_programmes["a"])


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_a_student_with_no_enrolments_sees_nothing(client: Client, two_programmes) -> None:
    client.force_login(StudentFactory())
    for body in _pages(client):
        assert "AAA101" not in body
        assert "BBB202" not in body
    assert "No lessons today" in client.get(reverse("timetable:today")).content.decode()


@pytest.mark.django_db
@time_machine.travel(MONDAY, tick=False)
def test_a_student_cannot_pick_another_user_with_query_parameters(
    client: Client, student, two_programmes, other_student
) -> None:
    client.force_login(student)
    url = reverse("timetable:today")

    body = client.get(url, {"user": other_student.pk, "student": other_student.pk}).content.decode()

    assert "BBB202" not in body


@pytest.mark.django_db
@pytest.mark.parametrize("url_name", ["timetable:today", "timetable:week"])
def test_private_timetable_pages_are_never_cached(client: Client, student, url_name: str) -> None:
    client.force_login(student)

    for headers in ({}, {"HX-Request": "true"}):
        response = client.get(reverse(url_name), headers=headers)
        assert "no-store" in response["Cache-Control"]
