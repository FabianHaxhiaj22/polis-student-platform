"""seed_demo: believable invented data, safe to run again, demo installs only."""

from datetime import date
from io import StringIO
from itertools import combinations

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.campus.models import Building, Room
from apps.core.models import AuditLog
from apps.courses import demo_seed
from apps.courses.models import Announcement, Course, Enrolment, Material, Programme
from apps.grades.models import Grade
from apps.timetable.models import TimetableSlot

DEMO_PW = "demo-password-for-tests-only-91"  # gitleaks:allow
TABLES = (
    User,
    Building,
    Room,
    Programme,
    Course,
    Enrolment,
    TimetableSlot,
    Material,
    Announcement,
    Grade,
    AuditLog,
)


def seed() -> str:
    out = StringIO()
    call_command("seed_demo", stdout=out)
    return out.getvalue()


def counts() -> dict[str, int]:
    return {model.__name__: model.objects.count() for model in TABLES}


def overlaps(a: TimetableSlot, b: TimetableSlot) -> bool:
    return a.weekday == b.weekday and a.start < b.end and b.start < a.end


def assert_no_clashes() -> None:
    slots = TimetableSlot.objects.select_related("course__programme", "course__professor")
    for a, b in combinations(slots, 2):
        if not overlaps(a, b):
            continue
        assert a.room_id != b.room_id, f"room clash {a} {b}"
        assert a.course.professor_id != b.course.professor_id, f"professor clash {a} {b}"
        assert a.course.programme_id != b.course.programme_id, f"programme clash {a} {b}"


@pytest.mark.django_db
def test_creates_the_demo_university() -> None:
    seed()

    assert Building.objects.count() == 2
    assert Room.objects.count() == 15
    assert Programme.objects.count() == 3
    assert Course.objects.count() == 12
    assert User.objects.filter(role=Role.PROFESSOR).count() == 6
    assert User.objects.filter(role=Role.STUDENT).count() == 40
    assert Enrolment.objects.count() == 160
    assert TimetableSlot.objects.count() == 24
    assert Material.objects.count() == 24
    assert 12 <= Announcement.objects.count() <= 24
    assert Grade.objects.filter(component="midterm").count() == 160
    assert 40 < Grade.objects.filter(component="project").count() < 120
    assert AuditLog.objects.filter(action="grades.grade_created").count() == Grade.objects.count()
    assert Material.objects.first().file.read().startswith(b"%PDF-")
    for course in Course.objects.all():
        assert course.source == "seed" and course.external_id
    assert_no_clashes()
    assert TimetableSlot.objects.values("room").distinct().count() >= 10  # spread around


@pytest.mark.django_db
def test_every_seeded_row_passes_model_validation() -> None:
    seed()

    for model in (Course, Enrolment, TimetableSlot, Room, Programme):
        for row in model.objects.all():
            row.full_clean()


@pytest.mark.django_db
def test_running_twice_changes_nothing() -> None:
    seed()
    before = counts()
    scores = list(Grade.objects.order_by("pk").values_list("score", "updated_at"))
    files = sorted(Material.objects.values_list("file", flat=True))

    seed()

    assert counts() == before
    assert list(Grade.objects.order_by("pk").values_list("score", "updated_at")) == scores
    assert sorted(Material.objects.values_list("file", flat=True)) == files


@pytest.mark.django_db
def test_a_grade_changed_by_hand_is_kept() -> None:
    seed()
    grade = Grade.objects.first()
    Grade.objects.filter(pk=grade.pk).update(score=1)

    seed()

    assert Grade.objects.get(pk=grade.pk).score == 1


@pytest.mark.django_db
def test_seeded_people_are_fake_and_cannot_log_in() -> None:
    seed()

    for user in User.objects.all():
        assert user.email.endswith("@polis-demo.example")
        assert not user.has_usable_password()
    victim = User.objects.filter(role=Role.PROFESSOR).first()
    Client().post(reverse("accounts:password_reset"), {"email": victim.email})
    assert not mail.outbox


@pytest.mark.django_db
def test_without_demo_accounts_it_says_how_to_get_them() -> None:
    assert "create_demo_accounts" in seed()


@pytest.mark.django_db
@pytest.mark.parametrize("seeded_first", [False, True])
def test_demo_accounts_are_woven_in(monkeypatch: pytest.MonkeyPatch, seeded_first: bool) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    if seeded_first:
        seed()
    call_command("create_demo_accounts", stdout=StringIO())

    output = seed()

    student = User.objects.get(email="student@polis-demo.example")
    professor = User.objects.get(email="professor@polis-demo.example")
    assert Enrolment.objects.filter(student=student).count() == 4
    assert Grade.objects.filter(enrolment__student=student, component="midterm").count() == 4
    assert professor.taught_courses.count() == 2
    assert professor.taught_courses.filter(enrolments__student=student).exists()
    assert student.check_password(DEMO_PW)  # untouched
    assert_no_clashes()
    for slot in TimetableSlot.objects.filter(course__enrolments__student=student):
        assert slot.course.code in output
        assert slot.room.code in output


@pytest.mark.django_db
@override_settings(DEMO_MODE=False)
def test_refuses_outside_demo_mode() -> None:
    with pytest.raises(CommandError, match="DEMO_MODE"):
        seed()
    assert counts() == dict.fromkeys(counts(), 0)


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 10, 1), (1, date(2026, 10, 1), date(2027, 2, 15))),
        (date(2027, 2, 15), (1, date(2026, 10, 1), date(2027, 2, 15))),
        (date(2027, 2, 16), (2, date(2027, 2, 16), date(2027, 7, 15))),
        (date(2027, 8, 20), (1, date(2027, 10, 1), date(2028, 2, 15))),
    ],
)
def test_semester_dates(today: date, expected: tuple[int, date, date]) -> None:
    assert demo_seed.semester_of(today) == expected
