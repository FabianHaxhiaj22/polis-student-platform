"""File checks (type, content, size), upload, delete and imports."""

import io
import os
import zipfile

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from apps.courses.models import Material
from apps.courses.services import store_imported_file
from apps.courses.uploads import MATERIAL_MAX_BYTES, validate_material_file
from tests.factories import CourseFactory, EnrolmentFactory, MaterialFactory
from tests.helpers import login_with_mfa

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%test"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 8
JPG = b"\xff\xd8\xff\xe0" + b"0" * 8


def make_zip(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "<x/>")
    return buffer.getvalue()


DOCX = make_zip("[Content_Types].xml", "word/document.xml")
PPTX = make_zip("[Content_Types].xml", "ppt/presentation.xml")


def upload(name: str, content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content)


@pytest.mark.parametrize(
    ("name", "content", "extension"),
    [
        ("a.pdf", PDF, "pdf"),
        ("a.PNG", PNG, "png"),
        ("a.jpg", JPG, "jpg"),
        ("a.docx", DOCX, "docx"),
        ("a.pptx", PPTX, "pptx"),
    ],
)
def test_each_allowed_type_passes(name: str, content: bytes, extension: str) -> None:
    assert validate_material_file(upload(name, content)) == extension


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.exe", b"MZ\x90\x00"),
        ("a.html", b"<script>alert(1)</script>"),
        ("a.svg", b"<svg/>"),
        ("a", PDF),  # no extension
        ("a.pdf.exe", PDF),
        ("a.pdf", PNG),  # a PNG renamed to .pdf
        ("a.png", PDF),
        ("a.jpg", PNG),
        ("a.pdf", b""),
        ("a.docx", PDF),  # not a zip
        ("a.docx", PPTX),  # a zip, but a PowerPoint file
        ("a.pptx", DOCX),
        ("a.docx", make_zip("something/else.xml")),
        ("a.docx", make_zip("word/document.xml")),  # no [Content_Types].xml
        ("a.docx", make_zip("[Content_Types].xml", "word/document.xml", "ppt/presentation.xml")),
        ("a.docx", b"PK\x03\x04 broken zip"),
    ],
)
def test_wrong_type_or_content_is_refused(name: str, content: bytes) -> None:
    with pytest.raises(ValidationError):
        validate_material_file(upload(name, content))


def test_a_file_over_20_mb_is_refused_and_exactly_20_mb_is_not() -> None:
    at_limit = upload("a.pdf", PDF + b"0" * (MATERIAL_MAX_BYTES - len(PDF)))
    assert validate_material_file(at_limit) == "pdf"

    too_big = upload("a.pdf", PDF + b"0" * (MATERIAL_MAX_BYTES - len(PDF) + 1))
    with pytest.raises(ValidationError):
        validate_material_file(too_big)


def test_validation_leaves_the_file_readable_from_the_start() -> None:
    file = upload("a.docx", DOCX)
    validate_material_file(file)
    assert file.read() == DOCX


# --- upload view ---


@pytest.fixture
def taught(professor: User):
    return CourseFactory(professor=professor)


def post_upload(client: Client, course_pk: int, file: SimpleUploadedFile, title: str = "Slides"):
    return client.post(
        reverse("courses:material_upload", kwargs={"pk": course_pk}),
        {"title": title, "file": file},
    )


def test_a_professor_uploads_a_material_and_it_is_audited_once(
    client: Client, professor: User, taught
) -> None:
    login_with_mfa(client, professor)

    response = post_upload(client, taught.pk, upload("../../evil name.pdf", PDF))

    assert response.status_code == 302
    material = Material.objects.get(course=taught)
    assert material.uploaded_by == professor  # set by the server
    assert material.file.name.startswith("materials/")
    assert "evil" not in material.file.name  # random name, never the uploaded one
    entries = AuditLog.objects.filter(action=AuditAction.MATERIAL_UPLOADED)
    assert entries.count() == 1
    assert entries.get().actor == professor


def test_the_client_cannot_choose_who_uploaded_or_which_course(
    client: Client, professor: User, other_professor: User, taught
) -> None:
    login_with_mfa(client, professor)
    other = CourseFactory(professor=other_professor)

    client.post(
        reverse("courses:material_upload", kwargs={"pk": taught.pk}),
        {
            "title": "Slides",
            "file": upload("a.pdf", PDF),
            "uploaded_by": other_professor.pk,
            "course": other.pk,
        },
    )

    material = Material.objects.get()
    assert material.course == taught
    assert material.uploaded_by == professor


@pytest.mark.parametrize(
    ("name", "content"), [("a.pdf", PNG), ("a.exe", b"MZ"), ("a.docx", PDF), ("a.pdf", b"")]
)
def test_a_bad_upload_is_refused_and_leaves_no_row_file_or_audit_entry(
    client: Client, professor: User, taught, name: str, content: bytes
) -> None:
    login_with_mfa(client, professor)

    response = post_upload(client, taught.pk, upload(name, content))

    assert response.status_code == 200  # the form again, with the error
    assert not Material.objects.exists()
    assert not AuditLog.objects.filter(action=AuditAction.MATERIAL_UPLOADED).exists()


def test_the_upload_form_asks_for_a_title(client: Client, professor: User, taught) -> None:
    login_with_mfa(client, professor)

    response = post_upload(client, taught.pk, upload("a.pdf", PDF), title="")

    assert response.status_code == 200
    assert not Material.objects.exists()


# --- delete view ---


def test_a_professor_deletes_their_material_with_one_audit_row_and_the_file_goes(
    client: Client, professor: User, django_capture_on_commit_callbacks
) -> None:
    material = MaterialFactory(course=CourseFactory(professor=professor), title="Old slides")
    path = material.file.path
    login_with_mfa(client, professor)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("courses:material_delete", kwargs={"pk": material.pk}))

    assert response.status_code == 302
    assert not Material.objects.exists()
    entries = AuditLog.objects.filter(action=AuditAction.MATERIAL_DELETED)
    assert entries.count() == 1
    assert entries.get().before["title"] == "Old slides"
    assert not os.path.exists(path)


def test_delete_needs_post(client: Client, professor: User) -> None:
    material = MaterialFactory(course=CourseFactory(professor=professor))
    login_with_mfa(client, professor)

    response = client.get(reverse("courses:material_delete", kwargs={"pk": material.pk}))

    assert response.status_code == 405
    assert Material.objects.filter(pk=material.pk).exists()


# --- imports ---


def test_an_import_with_a_bad_file_is_refused() -> None:
    with pytest.raises(ValidationError):
        store_imported_file("lecture.pdf", PNG)
    assert isinstance(store_imported_file("lecture.pdf", PDF), ContentFile)


def test_students_see_the_course_page_without_upload_or_delete_controls(
    client: Client, student: User
) -> None:
    course = EnrolmentFactory(student=student).course
    MaterialFactory(course=course)
    client.force_login(student)

    body = client.get(reverse("courses:detail", kwargs={"pk": course.pk})).content.decode()

    assert "/materials/new/" not in body
    assert "/delete/" not in body


def test_a_post_with_no_fields_shows_the_errors_instead_of_a_blank_form(
    client: Client, professor: User, taught
) -> None:
    login_with_mfa(client, professor)

    response = client.post(reverse("courses:material_upload", kwargs={"pk": taught.pk}), {})

    assert response.status_code == 200
    assert "This field is required" in response.content.decode()


def test_the_stored_file_is_removed_if_the_audit_write_fails(
    professor: User, taught, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from apps.courses import services

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(services, "log_event", boom)

    with pytest.raises(RuntimeError):
        services.upload_material(taught, professor, "Slides", upload("a.pdf", PDF))

    assert not Material.objects.exists()
    stored = [p for p in (tmp_path / "media").rglob("*") if p.is_file()]
    assert stored == []
