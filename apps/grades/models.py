"""Grades. Create and change them only through services.record_grade, which audits them."""

from typing import ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Grade(models.Model):
    class Component(models.TextChoices):
        MIDTERM = "midterm", _("Midterm")
        FINAL = "final", _("Final")
        PROJECT = "project", _("Project")

    enrolment = models.ForeignKey(
        "courses.Enrolment", on_delete=models.PROTECT, related_name="grades"
    )
    component = models.CharField(_("component"), max_length=16, choices=Component)
    score = models.DecimalField(
        _("score"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["enrolment", "component"], name="unique_grade"),
            models.CheckConstraint(
                condition=models.Q(score__gte=0, score__lte=100), name="grade_score_0_to_100"
            ),
            models.CheckConstraint(
                condition=models.Q(component__in=["midterm", "final", "project"]),
                name="grade_known_component",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.component} grade of enrolment {self.enrolment_id}"  # never the score
