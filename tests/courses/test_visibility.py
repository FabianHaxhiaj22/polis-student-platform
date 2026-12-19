"""`visible_to` is the only way course pages read courses and materials."""

import pytest

from apps.accounts.models import User
from apps.courses.models import Course, Material
from tests.factories import (
    AdminFactory,
    CourseFactory,
    EnrolmentFactory,
    MaterialFactory,
    ProfessorFactory,
    StudentFactory,
)

pytestmark = pytest.mark.django_db


def test_a_student_sees_only_enrolled_courses_and_their_materials() -> None:
    student = StudentFactory()
    mine = EnrolmentFactory(student=student).course
    other = CourseFactory()
    mine_material = MaterialFactory(course=mine)
    MaterialFactory(course=other)

    assert list(Course.objects.visible_to(student)) == [mine]
    assert list(Material.objects.visible_to(student)) == [mine_material]


def test_a_professor_sees_only_the_courses_they_teach() -> None:
    professor = ProfessorFactory()
    mine = CourseFactory(professor=professor)
    CourseFactory()
    material = MaterialFactory(course=mine)
    MaterialFactory()

    assert list(Course.objects.visible_to(professor)) == [mine]
    assert list(Material.objects.visible_to(professor)) == [material]


@pytest.mark.parametrize("make", [AdminFactory, None])
def test_admins_and_anonymous_users_see_nothing(make: type | None) -> None:
    from django.contrib.auth.models import AnonymousUser

    EnrolmentFactory()
    MaterialFactory()
    user: User | AnonymousUser = make() if make else AnonymousUser()

    assert not Course.objects.visible_to(user).exists()
    assert not Material.objects.visible_to(user).exists()


def test_two_enrolments_never_repeat_a_course() -> None:
    student = StudentFactory()
    course = EnrolmentFactory(student=student).course
    MaterialFactory(course=course)
    MaterialFactory(course=course)

    assert Course.objects.visible_to(student).count() == 1
    assert Material.objects.visible_to(student).count() == 2
