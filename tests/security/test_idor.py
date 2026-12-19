"""IDOR: asking for another user's course or material with a guessed id gets nothing.

Student A is enrolled in course A (material A); student B in course B. Professor A teaches
course A, professor B course B. Every swap must answer 403 or 404 and leak none of A's data.
"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
import time_machine
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Course, Enrolment, Material
from apps.courses.signing import make_file_token
from tests.factories import CourseFactory, EnrolmentFactory, MaterialFactory

SECRET_TITLE = "Zx-secret-title-of-course-A"
SECRET_MATERIAL = "Zx-secret-material-of-course-A"


@dataclass
class World:
    course_a: Course
    course_b: Course
    material_a: Material
    material_b: Material


@pytest.fixture
def world(student: User, other_student: User, professor: User, other_professor: User) -> World:
    course_a = CourseFactory(professor=professor, title=SECRET_TITLE)
    course_b = CourseFactory(professor=other_professor)
    EnrolmentFactory(student=student, course=course_a)
    EnrolmentFactory(student=other_student, course=course_b)
    return World(
        course_a,
        course_b,
        MaterialFactory(course=course_a, title=SECRET_MATERIAL),
        MaterialFactory(course=course_b),
    )


def assert_leaks_nothing(response) -> None:
    body = response.content.decode(errors="ignore")
    assert SECRET_TITLE not in body
    assert SECRET_MATERIAL not in body
    assert response.status_code in {403, 404}


@pytest.mark.parametrize("kind", ["other_student", "other_professor"])
@pytest.mark.django_db
def test_another_users_course_page_is_404(
    client_for: Callable[[str], Client], world: World, kind: str
) -> None:
    response = client_for(kind).get(reverse("courses:detail", kwargs={"pk": world.course_a.pk}))

    assert_leaks_nothing(response)
    assert response.status_code == 404


@pytest.mark.parametrize("kind", ["other_student", "other_professor", "admin_user"])
@pytest.mark.django_db
def test_another_users_material_link_is_403(
    client_for: Callable[[str], Client], world: World, kind: str
) -> None:
    response = client_for(kind).get(reverse("courses:material", kwargs={"pk": world.material_a.pk}))

    assert_leaks_nothing(response)
    assert response.status_code == 403


@pytest.mark.django_db
def test_a_material_id_that_does_not_exist_looks_the_same_as_one_that_does(
    client_for: Callable[[str], Client], world: World
) -> None:
    client = client_for("other_student")
    real = client.get(reverse("courses:material", kwargs={"pk": world.material_a.pk}))
    missing = client.get(reverse("courses:material", kwargs={"pk": 999_999}))

    assert real.status_code == missing.status_code == 403


@pytest.mark.django_db
def test_a_download_link_made_for_student_a_is_useless_to_student_b(
    client_for: Callable[[str], Client], world: World, student: User
) -> None:
    token = make_file_token(world.material_a, student)

    response = client_for("other_student").get(
        reverse("courses:material_file", kwargs={"token": token})
    )

    assert_leaks_nothing(response)


@pytest.mark.django_db
def test_a_download_link_stops_working_when_the_enrolment_ends(
    client_for: Callable[[str], Client], world: World, student: User
) -> None:
    token = make_file_token(world.material_a, student)
    Enrolment.objects.filter(student=student, course=world.course_a).delete()

    response = client_for("student").get(reverse("courses:material_file", kwargs={"token": token}))

    assert response.status_code == 403


@pytest.mark.django_db
def test_a_download_link_expires_after_five_minutes(
    client_for: Callable[[str], Client], world: World, student: User
) -> None:
    with time_machine.travel("2026-12-20 10:00:00+00:00", tick=False) as clock:
        token = make_file_token(world.material_a, student)
        url = reverse("courses:material_file", kwargs={"token": token})
        client = client_for("student")
        assert client.get(url).status_code == 200
        clock.shift(301)
        assert client.get(url).status_code == 403


@pytest.mark.django_db
def test_a_link_for_one_material_cannot_be_swapped_for_another(
    client_for: Callable[[str], Client], world: World, student: User
) -> None:
    """Editing the token to name another material breaks the signature."""
    token = make_file_token(world.material_a, student)
    other_token = make_file_token(world.material_b, student)
    forged = other_token.split(":")[0] + ":" + token.split(":", 1)[1]

    response = client_for("student").get(reverse("courses:material_file", kwargs={"token": forged}))

    assert response.status_code == 403
