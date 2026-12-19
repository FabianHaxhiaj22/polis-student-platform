"""CourseSource adapter: importing twice updates its own rows instead of duplicating them."""

from dataclasses import replace

import pytest

from apps.courses.models import Announcement, Course, Material, Source
from apps.courses.services import import_from
from apps.courses.sources.base import AnnouncementData, CourseData, MaterialData
from apps.courses.sources.local import LocalSource
from tests.factories import (
    AnnouncementFactory,
    CourseFactory,
    MaterialFactory,
    ProfessorFactory,
    ProgrammeFactory,
)


class FakeSource:
    name = Source.SEED

    def __init__(self, course: CourseData) -> None:
        self.course = course

    def list_courses(self) -> list[CourseData]:
        return [self.course]

    def list_materials(self, course: CourseData) -> list[MaterialData]:
        return [
            MaterialData("m1", "Slides", "slides.pdf", b"%PDF-1.4", course.professor_email),
        ]

    def list_announcements(self, course: CourseData) -> list[AnnouncementData]:
        return [AnnouncementData("a1", "Hello", "Body", course.professor_email)]


@pytest.mark.django_db
def test_importing_twice_updates_instead_of_duplicating() -> None:
    programme = ProgrammeFactory()
    professor = ProfessorFactory()
    data = CourseData("c1", "IMP1", "Old title", programme.name, programme.year, 1, professor.email)

    import_from(FakeSource(data))
    file_name = Material.objects.get().file.name
    import_from(FakeSource(replace(data, title="New title")))

    course = Course.objects.get()
    assert (course.title, course.source, course.external_id) == ("New title", "seed", "c1")
    assert Material.objects.get().file.name == file_name  # not written again
    assert Announcement.objects.count() == 1


@pytest.mark.django_db
def test_an_import_cannot_make_a_non_professor_teach() -> None:
    from django.core.exceptions import ValidationError

    from tests.factories import StudentFactory

    programme = ProgrammeFactory()
    data = CourseData("c1", "IMP1", "T", programme.name, programme.year, 1, StudentFactory().email)

    with pytest.raises(ValidationError):
        import_from(FakeSource(data))
    assert not Course.objects.exists()


@pytest.mark.django_db
def test_local_source_reads_our_tables() -> None:
    course = CourseFactory()
    MaterialFactory(course=course, title="M")
    AnnouncementFactory(course=course, title="A")
    CourseFactory()
    source = LocalSource()

    [found, _other] = source.list_courses()

    assert (found.code, found.professor_email) == (course.code, course.professor.email)
    assert [m.title for m in source.list_materials(found)] == ["M"]
    assert [a.title for a in source.list_announcements(found)] == ["A"]


@pytest.mark.django_db
def test_local_data_cannot_be_imported_back() -> None:
    CourseFactory()

    with pytest.raises(ValueError, match="read-only"):
        import_from(LocalSource())


def test_floor_plans_keep_only_image_extensions() -> None:
    from apps.campus.models import Building, floor_plan_path

    assert floor_plan_path(Building(), "plan.PNG").endswith(".png")
    for name in ("plan.svg", "plan.html", "plan"):
        assert floor_plan_path(Building(), name).endswith(".bin")
