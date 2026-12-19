"""Programmes, courses, enrolments, materials and announcements.

Courses, materials and announcements carry `source` + `external_id`, so an import (the seed
today, Classroom later) updates its own rows instead of duplicating them (see sources/).
Nothing here cascades: users are deactivated, never deleted, and courses with data stay.
"""

from typing import ClassVar, Self
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Role

MATERIAL_EXTENSIONS = ("pdf", "pptx", "docx", "png", "jpg")


class Source(models.TextChoices):
    LOCAL = "local", _("Local")
    SEED = "seed", _("Demo seed")


def source_constraints(model: str) -> list[models.BaseConstraint]:
    return [
        models.UniqueConstraint(
            fields=["source", "external_id"], name=f"{model}_unique_source_external_id"
        ),
        # "" would count as a value and clash; "no id" is NULL.
        models.CheckConstraint(
            condition=~models.Q(external_id=""), name=f"{model}_external_id_not_empty"
        ),
    ]


class Sourced(models.Model):
    source = models.CharField(max_length=16, choices=Source, default=Source.LOCAL)
    external_id = models.CharField(max_length=100, null=True, blank=True)  # noqa: DJ001

    class Meta:
        abstract = True


class Programme(models.Model):
    name = models.CharField(_("name"), max_length=150)
    faculty = models.CharField(_("faculty"), max_length=150)
    year = models.PositiveSmallIntegerField(_("year"))

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["name", "year"], name="unique_programme_year"),
            models.CheckConstraint(
                condition=models.Q(year__gte=1, year__lte=5), name="programme_year_1_to_5"
            ),
        ]

    def __str__(self) -> str:
        return gettext("%(name)s, year %(year)s") % {"name": self.name, "year": self.year}


class CourseQuerySet(models.QuerySet["Course"]):
    def visible_to(self, user: AbstractBaseUser | AnonymousUser) -> Self:
        """The courses this user may see: a student's enrolled ones, a professor's own.

        Anyone else (admins, anonymous) gets nothing: use this for every user-facing read."""
        if not user.is_authenticated:
            return self.none()
        if user.role == Role.STUDENT:
            return self.filter(enrolments__student=user)
        if user.role == Role.PROFESSOR:
            return self.filter(professor=user)
        return self.none()


class MaterialQuerySet(models.QuerySet["Material"]):
    def visible_to(self, user: AbstractBaseUser | AnonymousUser) -> Self:
        """The materials of the courses this user may see (see `CourseQuerySet.visible_to`)."""
        return self.filter(course__in=Course.objects.visible_to(user))


class Course(Sourced):
    code = models.CharField(_("code"), max_length=16, unique=True)
    title = models.CharField(_("title"), max_length=200)
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="courses")
    semester = models.PositiveSmallIntegerField(_("semester"))
    professor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="taught_courses",
        limit_choices_to={"role": Role.PROFESSOR},
    )

    objects = CourseQuerySet.as_manager()

    class Meta:
        constraints: ClassVar = [
            *source_constraints("course"),
            models.CheckConstraint(
                condition=models.Q(semester__in=[1, 2]), name="course_semester_1_or_2"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.title}"

    def clean(self) -> None:
        if self.professor_id and self.professor.role != Role.PROFESSOR:
            raise ValidationError({"professor": _("Only a professor can teach a course.")})


class Enrolment(models.Model):
    """Which student takes which course. This decides what a student may see."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="enrolments",
        limit_choices_to={"role": Role.STUDENT},
    )
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrolments")

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["student", "course"], name="unique_enrolment"),
        ]

    def __str__(self) -> str:
        return f"enrolment {self.pk}: user {self.student_id} in course {self.course_id}"

    def clean(self) -> None:
        if self.student_id and self.student.role != Role.STUDENT:
            raise ValidationError({"student": _("Only a student can be enrolled.")})


def material_path(instance: "Material", filename: str) -> str:
    """A random name: the uploaded file name never reaches the storage path."""
    extension = filename.rsplit(".", 1)[-1].lower()
    if extension not in MATERIAL_EXTENSIONS:
        extension = "bin"
    return f"materials/{uuid4().hex}.{extension}"


class Material(Sourced):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="materials")
    title = models.CharField(_("title"), max_length=200)
    file = models.FileField(_("file"), upload_to=material_path)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)

    objects = MaterialQuerySet.as_manager()

    class Meta:
        constraints: ClassVar = source_constraints("material")

    def __str__(self) -> str:
        return self.title


class Announcement(Sourced):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="announcements")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(_("title"), max_length=200)
    body = models.TextField(_("body"), max_length=5000)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints: ClassVar = source_constraints("announcement")

    def __str__(self) -> str:
        return self.title
