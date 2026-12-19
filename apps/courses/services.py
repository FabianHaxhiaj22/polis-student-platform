"""Course actions."""

from django.core.files import File
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import HttpRequest

from apps.accounts.models import User
from apps.core.audit import AuditAction, log_event

from .models import Announcement, Course, Material, Programme, Source
from .sources.base import CourseSource
from .uploads import validate_material_file


def store_imported_file(filename: str, content: bytes) -> ContentFile:
    """Check an imported file like an upload (type, content, size) before it is stored."""
    file = ContentFile(content, name=filename)
    validate_material_file(file)
    return file


@transaction.atomic
def upload_material(
    course: Course, professor: User, title: str, file: File, request: HttpRequest | None = None
) -> Material:
    """Store a checked file as a material of `course`, uploaded by `professor`, and audit it."""
    material = Material(course=course, title=title, file=file, uploaded_by=professor)
    material.full_clean()
    material.save()
    stored = material.file
    try:
        log_event(
            AuditAction.MATERIAL_UPLOADED,
            actor=professor,
            target=material,
            after={"course": course.code, "title": title, "source": str(Source.LOCAL)},
            request=request,
        )
    except Exception:
        # The rows roll back with the transaction; don't leave the file behind.
        stored.storage.delete(stored.name)
        raise
    return material


@transaction.atomic
def delete_material(
    material: Material, professor: User, request: HttpRequest | None = None
) -> None:
    """Delete a material and its stored file, and audit it (with what it was)."""
    stored = material.file
    log_event(
        AuditAction.MATERIAL_DELETED,
        actor=professor,
        target=material,
        before={"course": material.course.code, "title": material.title},
        request=request,
    )
    material.delete()
    # Remove the file only once the database change is committed.
    if stored.name:
        transaction.on_commit(lambda: stored.storage.delete(stored.name))


@transaction.atomic
def import_from(source: CourseSource) -> None:
    """Create or update the source's courses, materials and announcements.

    Rows are matched on (source, external_id), so running it again never duplicates. A stored
    file, an uploader and an author are set only when the row is created. Every row passes
    model validation, and every new file passes the upload checks (type, content, size);
    programmes and users must already exist."""
    if source.name == Source.LOCAL:
        raise ValueError("LocalSource is read-only: its rows are already in the database.")
    for data in source.list_courses():
        course = _existing(Course, source.name, data.external_id) or Course(
            source=source.name, external_id=data.external_id
        )
        course.code = data.code
        course.title = data.title
        course.programme = Programme.objects.get(name=data.programme_name, year=data.programme_year)
        course.semester = data.semester
        course.professor = User.objects.get(email=data.professor_email)
        course.full_clean()
        course.save()

        for item in source.list_materials(data):
            material = _existing(Material, source.name, item.external_id)
            if material is None:
                if item.content is None:
                    continue  # nothing to store
                material = Material(
                    source=source.name,
                    external_id=item.external_id,
                    uploaded_by=User.objects.get(email=item.uploaded_by_email),
                    file=store_imported_file(item.filename, item.content),
                )
            created = material.pk is None
            material.course = course
            material.title = item.title
            material.save()
            if created:
                log_event(
                    AuditAction.MATERIAL_UPLOADED,
                    target=material,
                    after={"course": course.code, "source": str(source.name)},
                )

        for item in source.list_announcements(data):
            announcement = _existing(Announcement, source.name, item.external_id) or Announcement(
                source=source.name,
                external_id=item.external_id,
                author=User.objects.get(email=item.author_email),
            )
            announcement.course = course
            announcement.title = item.title
            announcement.body = item.body
            announcement.full_clean()
            announcement.save()


def _existing[ModelT: (Course, Material, Announcement)](
    model: type[ModelT], source: str, external_id: str
) -> ModelT | None:
    return model.objects.filter(source=source, external_id=external_id).first()
