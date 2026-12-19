from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from apps.grades.models import Grade
from apps.grades.services import record_grade
from tests.factories import EnrolmentFactory, GradeFactory


def grade_rows() -> list[AuditLog]:
    return list(AuditLog.objects.filter(action__startswith="grades.").order_by("pk"))


@pytest.mark.django_db
def test_one_grade_per_enrolment_and_component() -> None:
    grade = GradeFactory()
    GradeFactory(enrolment=grade.enrolment, component=Grade.Component.FINAL)
    with pytest.raises(IntegrityError):
        GradeFactory(enrolment=grade.enrolment, component=Grade.Component.MIDTERM)


@pytest.mark.django_db
@pytest.mark.parametrize("score", ["-0.01", "100.01"])
def test_the_database_keeps_scores_between_0_and_100(score: str) -> None:
    with pytest.raises(IntegrityError):
        GradeFactory(score=Decimal(score))


@pytest.mark.django_db
def test_component_is_checked_by_the_database() -> None:
    with pytest.raises(IntegrityError):
        GradeFactory(component="bonus")


@pytest.mark.django_db
def test_record_grade_writes_one_audit_row_per_change_with_old_and_new() -> None:
    enrolment = EnrolmentFactory()
    professor = enrolment.course.professor
    who = {"entered_by": professor, "actor": professor}

    grade = record_grade(enrolment, Grade.Component.MIDTERM, "70", **who)
    record_grade(enrolment, Grade.Component.MIDTERM, "85.5", **who)
    record_grade(enrolment, Grade.Component.MIDTERM, "85.50", **who)  # no change

    created, updated = grade_rows()
    assert created.action == str(AuditAction.GRADE_CREATED)
    assert created.actor == professor
    assert created.target_id == str(grade.pk)
    assert created.before is None
    assert created.after == {"component": "midterm", "score": "70.00"}
    assert updated.action == str(AuditAction.GRADE_UPDATED)
    assert updated.before == {"score": "70.00"}
    assert updated.after == {"component": "midterm", "score": "85.50"}
    assert Grade.objects.get().score == Decimal("85.50")


@pytest.mark.django_db
@pytest.mark.parametrize("score", ["101", "-1", "50.005", "abc", "NaN", 100.001, None])
def test_record_grade_refuses_a_bad_score_and_writes_nothing(score: object) -> None:
    enrolment = EnrolmentFactory()
    professor = enrolment.course.professor

    with pytest.raises(ValidationError):
        record_grade(
            enrolment, Grade.Component.MIDTERM, score, entered_by=professor, actor=professor
        )

    assert not Grade.objects.exists()
    assert not grade_rows()
