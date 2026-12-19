"""Course actions."""

from django.core.files.base import ContentFile
from django.db import transaction

from apps.accounts.models import User

from .models import Announcement, Course, Material, Programme
from .sources.base import CourseSource


@transaction.atomic
def import_from(source: CourseSource) -> None:
    """Create or update the source's courses, materials and announcements.

    Rows are matched on (source, external_id), so running it again never duplicates. A stored
    file, an uploader and an author are set only when the row is created. Every row passes
    model validation; programmes and users must already exist."""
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
                    file=ContentFile(item.content, name=item.filename),
                )
            material.course = course
            material.title = item.title
            material.save()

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
