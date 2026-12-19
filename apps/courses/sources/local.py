"""Reads our own tables. Not scoped to a user: never call it from a view."""

from apps.courses.models import Announcement, Course, Material, Source

from .base import AnnouncementData, CourseData, MaterialData


class LocalSource:
    name = Source.LOCAL

    def list_courses(self) -> list[CourseData]:
        courses = Course.objects.select_related("programme", "professor").order_by("pk")
        return [
            CourseData(
                external_id=course.external_id or str(course.pk),
                code=course.code,
                title=course.title,
                programme_name=course.programme.name,
                programme_year=course.programme.year,
                semester=course.semester,
                professor_email=course.professor.email,
            )
            for course in courses
        ]

    def list_materials(self, course: CourseData) -> list[MaterialData]:
        rows = Material.objects.filter(course__code=course.code).select_related("uploaded_by")
        return [
            MaterialData(
                external_id=row.external_id or str(row.pk),
                title=row.title,
                filename=row.file.name,
                content=None,
                uploaded_by_email=row.uploaded_by.email,
            )
            for row in rows.order_by("pk")
        ]

    def list_announcements(self, course: CourseData) -> list[AnnouncementData]:
        rows = Announcement.objects.filter(course__code=course.code).select_related("author")
        return [
            AnnouncementData(
                external_id=row.external_id or str(row.pk),
                title=row.title,
                body=row.body,
                author_email=row.author.email,
            )
            for row in rows.order_by("pk")
        ]
