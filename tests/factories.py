"""Test data factories. Synthetic only: `.example` emails (RFC 2606), made-up names."""

from datetime import date, time
from decimal import Decimal
from typing import Any

import factory

from apps.accounts.models import Role, User
from apps.campus.models import Building, Room
from apps.courses.models import Announcement, Course, Enrolment, Material, Programme
from apps.grades.models import Grade
from apps.timetable.models import TimetableSlot

# Dummy password for test accounts only; never used outside the test database.
TEST_PASSWORD = "correct-horse-battery-staple-42"  # gitleaks:allow


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@polis-test.example")
    name = factory.Sequence(lambda n: f"Test User {n}")
    role = Role.STUDENT
    is_active = True

    @factory.post_generation
    def password(obj: User, create: bool, extracted: str | None, **kwargs: Any) -> None:
        obj.set_password(extracted or TEST_PASSWORD)
        if create:
            obj.save(update_fields=["password"])


class StudentFactory(UserFactory):
    role = Role.STUDENT


class ProfessorFactory(UserFactory):
    role = Role.PROFESSOR


class AdminFactory(UserFactory):
    role = Role.ADMIN


class BuildingFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Building

    name = factory.Sequence(lambda n: f"Test Building {n}")


class RoomFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Room

    building = factory.SubFactory(BuildingFactory)
    code = factory.Sequence(lambda n: f"T{n}")
    floor = 1
    capacity = 30


class ProgrammeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Programme

    name = factory.Sequence(lambda n: f"Test Programme {n}")
    faculty = "Test Faculty"
    year = 1


class CourseFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Course

    code = factory.Sequence(lambda n: f"TST{n}")
    title = factory.Sequence(lambda n: f"Test Course {n}")
    programme = factory.SubFactory(ProgrammeFactory)
    semester = 1
    professor = factory.SubFactory(ProfessorFactory)


class EnrolmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Enrolment

    student = factory.SubFactory(StudentFactory)
    course = factory.SubFactory(CourseFactory)


class TimetableSlotFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TimetableSlot

    course = factory.SubFactory(CourseFactory)
    room = factory.SubFactory(RoomFactory)
    weekday = 0
    start = time(9, 0)
    end = time(10, 30)
    valid_from = date(2026, 10, 1)
    valid_to = date(2027, 2, 15)


class MaterialFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Material

    course = factory.SubFactory(CourseFactory)
    title = "Test material"
    file = factory.django.FileField(filename="test.pdf", data=b"%PDF-1.4 test")
    uploaded_by = factory.SelfAttribute("course.professor")


class AnnouncementFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Announcement

    course = factory.SubFactory(CourseFactory)
    title = "Test announcement"
    body = "Test body"
    author = factory.SelfAttribute("course.professor")


class GradeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Grade

    enrolment = factory.SubFactory(EnrolmentFactory)
    component = Grade.Component.MIDTERM
    score = Decimal("80.00")
    entered_by = factory.SelfAttribute("enrolment.course.professor")
