import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from factory.django import DjangoModelFactory

from apps.courses.models import Source
from tests.factories import (
    AnnouncementFactory,
    CourseFactory,
    EnrolmentFactory,
    MaterialFactory,
    ProfessorFactory,
    ProgrammeFactory,
    StudentFactory,
)


@pytest.mark.django_db
def test_programme_is_unique_per_name_and_year_and_year_is_checked() -> None:
    ProgrammeFactory(name="P", year=1)
    ProgrammeFactory(name="P", year=2)
    with pytest.raises(IntegrityError):
        ProgrammeFactory(name="P", year=1)


@pytest.mark.django_db
@pytest.mark.parametrize("year", [0, 6])
def test_programme_year_range(year: int) -> None:
    with pytest.raises(IntegrityError):
        ProgrammeFactory(year=year)


@pytest.mark.django_db
def test_course_semester_is_one_or_two() -> None:
    with pytest.raises(IntegrityError):
        CourseFactory(semester=3)


@pytest.mark.django_db
def test_a_student_is_enrolled_once_per_course() -> None:
    enrolment = EnrolmentFactory()
    with pytest.raises(IntegrityError):
        EnrolmentFactory(student=enrolment.student, course=enrolment.course)


@pytest.mark.django_db
def test_only_professors_teach_and_only_students_enrol() -> None:
    course = CourseFactory()
    course.professor = StudentFactory()
    with pytest.raises(ValidationError) as error:
        course.full_clean()
    assert "professor" in error.value.message_dict

    enrolment = EnrolmentFactory()
    enrolment.student = ProfessorFactory()
    with pytest.raises(ValidationError) as error:
        enrolment.full_clean()
    assert "student" in error.value.message_dict


@pytest.mark.django_db
@pytest.mark.parametrize("factory", [CourseFactory, MaterialFactory, AnnouncementFactory])
def test_source_and_external_id_are_unique_together(factory: type[DjangoModelFactory]) -> None:
    factory(source=Source.SEED, external_id="x")
    factory(source=Source.LOCAL, external_id="x")
    factory(source=Source.LOCAL, external_id=None)
    factory(source=Source.LOCAL, external_id=None)  # local rows without an id don't clash
    with pytest.raises(IntegrityError):
        factory(source=Source.SEED, external_id="x")


@pytest.mark.django_db
@pytest.mark.parametrize("factory", [CourseFactory, MaterialFactory, AnnouncementFactory])
def test_external_id_cannot_be_empty_text(factory: type[DjangoModelFactory]) -> None:
    with pytest.raises(IntegrityError):
        factory(external_id="")


@pytest.mark.django_db
def test_material_files_get_random_names() -> None:
    first, second = MaterialFactory(), MaterialFactory()
    assert first.file.name.startswith("materials/")
    assert "test" not in first.file.name
    assert first.file.name != second.file.name
    assert first.file.name.endswith(".pdf")


@pytest.mark.django_db
def test_nothing_with_grades_or_enrolments_is_deleted_by_cascade() -> None:
    enrolment = EnrolmentFactory()
    for thing in (enrolment.course, enrolment.student, enrolment.course.programme):
        with pytest.raises(ProtectedError):
            thing.delete()
