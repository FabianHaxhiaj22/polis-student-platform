"""The only way to create or change a grade, so no change can miss the audit log."""

from django.db import transaction
from django.http import HttpRequest

from apps.accounts.models import User
from apps.core.audit import AuditAction, log_event
from apps.courses.models import Enrolment

from .models import Grade


def record_grade(
    enrolment: Enrolment,
    component: str,
    score: object,
    *,
    entered_by: User,
    actor: User | None,
    request: HttpRequest | None = None,
    source: str | None = None,
) -> Grade:
    """Create or change one grade and write one audit row with the old and new score.

    Saving the same score again changes and logs nothing. Raises ValidationError for a bad
    score. The caller must already have checked that `actor` may grade this course."""
    with transaction.atomic():
        # Lock the enrolment: two requests can't both "create" the same grade.
        Enrolment.objects.select_for_update().get(pk=enrolment.pk)
        grade = Grade.objects.filter(enrolment=enrolment, component=component).first()
        before = None
        if grade is None:
            grade = Grade(enrolment=enrolment, component=component)
            action = AuditAction.GRADE_CREATED
        else:
            before = {"score": f"{grade.score:.2f}"}
            action = AuditAction.GRADE_UPDATED
        grade.score = Grade._meta.get_field("score").clean(
            str(score), grade
        )  # str: no float rounding
        if before is not None and before["score"] == f"{grade.score:.2f}":
            return grade
        grade.entered_by = entered_by
        grade.full_clean(
            exclude=["enrolment", "entered_by"], validate_unique=False, validate_constraints=False
        )
        grade.save()
        log_event(
            action,
            actor=actor,
            target=grade,
            before=before,
            after={
                "component": grade.component,
                "score": f"{grade.score:.2f}",
                **({"source": source} if source else {}),
            },
            request=request,
        )
    return grade
