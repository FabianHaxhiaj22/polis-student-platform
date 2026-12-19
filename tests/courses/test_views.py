"""Course pages: what each role sees, and how a download is served."""

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.courses.models import Material
from tests.factories import CourseFactory, EnrolmentFactory, MaterialFactory
from tests.helpers import login_with_mfa

pytestmark = pytest.mark.django_db


def test_a_student_lists_only_their_courses(client: Client, student: User) -> None:
    mine = EnrolmentFactory(student=student, course=CourseFactory(title="Mine 101")).course
    CourseFactory(title="Not mine 202")
    client.force_login(student)

    body = client.get(reverse("courses:list")).content.decode()

    assert mine.title in body
    assert "Not mine 202" not in body


def test_a_professor_lists_only_courses_they_teach(client: Client, professor: User) -> None:
    CourseFactory(professor=professor, title="Taught 101")
    CourseFactory(title="Taught by someone else")
    login_with_mfa(client, professor)

    body = client.get(reverse("courses:list")).content.decode()

    assert "Taught 101" in body
    assert "Taught by someone else" not in body


def test_the_course_page_lists_its_materials(client: Client, student: User) -> None:
    course = EnrolmentFactory(student=student).course
    material = MaterialFactory(course=course, title="Week 1 slides")
    client.force_login(student)

    body = client.get(reverse("courses:detail", kwargs={"pk": course.pk})).content.decode()

    assert "Week 1 slides" in body
    assert reverse("courses:material", kwargs={"pk": material.pk}) in body


def test_the_material_link_sends_the_student_to_a_signed_file_link(
    client: Client, student: User
) -> None:
    material = MaterialFactory(course=EnrolmentFactory(student=student).course)
    client.force_login(student)

    response = client.get(reverse("courses:material", kwargs={"pk": material.pk}))

    assert response.status_code == 302
    assert response["Location"].startswith("/courses/files/")
    assert "no-store" in response["Cache-Control"]


def test_a_download_is_an_attachment_with_a_safe_name(client: Client, student: User) -> None:
    material = MaterialFactory(
        course=EnrolmentFactory(student=student).course, title='../Week 1 "slides"\r\n'
    )
    client.force_login(student)
    link = client.get(reverse("courses:material", kwargs={"pk": material.pk}))["Location"]

    response = client.get(link)

    assert response.status_code == 200
    assert b"".join(response.streaming_content) == b"%PDF-1.4 test"
    disposition = response["Content-Disposition"]
    assert disposition.startswith("attachment;")
    assert 'filename="week-1-slides.pdf"' in disposition
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in response["Cache-Control"]
    assert "private" in response["Cache-Control"]


def test_the_stored_file_is_not_served_from_media(client: Client, student: User) -> None:
    material = MaterialFactory(course=EnrolmentFactory(student=student).course)
    client.force_login(student)

    assert client.get(material.file.url).status_code == 404


def test_a_material_with_no_stored_file_is_a_404_not_a_crash(client: Client, student: User) -> None:
    material = MaterialFactory(course=EnrolmentFactory(student=student).course)
    client.force_login(student)
    token_url = client.get(reverse("courses:material", kwargs={"pk": material.pk}))["Location"]
    Material.objects.filter(pk=material.pk).update(file="")

    assert client.get(token_url).status_code == 404


def test_a_stored_file_that_vanished_from_disk_is_a_404(client: Client, student: User) -> None:
    material = MaterialFactory(course=EnrolmentFactory(student=student).course)
    client.force_login(student)
    link = client.get(reverse("courses:material", kwargs={"pk": material.pk}))["Location"]
    material.file.delete(save=False)

    assert client.get(link).status_code == 404


def test_a_file_with_a_type_outside_the_allow_list_is_never_served(
    client: Client, student: User
) -> None:
    material = MaterialFactory(course=EnrolmentFactory(student=student).course)
    Material.objects.filter(pk=material.pk).update(file="materials/abc.html")
    client.force_login(student)
    link = client.get(reverse("courses:material", kwargs={"pk": material.pk}))["Location"]

    assert client.get(link).status_code == 404
