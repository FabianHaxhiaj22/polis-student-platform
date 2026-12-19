"""Weekly teaching slots. Times are local wall-clock times (Europe/Tirane), not UTC."""

from datetime import date
from typing import ClassVar, Self

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Role


class Weekday(models.IntegerChoices):
    """Same numbers as `date.weekday()`."""

    MONDAY = 0, _("Monday")
    TUESDAY = 1, _("Tuesday")
    WEDNESDAY = 2, _("Wednesday")
    THURSDAY = 3, _("Thursday")
    FRIDAY = 4, _("Friday")
    SATURDAY = 5, _("Saturday")
    SUNDAY = 6, _("Sunday")


class TimetableSlotQuerySet(models.QuerySet["TimetableSlot"]):
    def visible_to(self, user: AbstractBaseUser | AnonymousUser) -> Self:
        """The lessons this user may see: a student's own courses, a professor's own teaching.

        Anyone else (admins, anonymous) gets nothing: use this for every user-facing list."""
        if not user.is_authenticated:
            return self.none()
        if user.role == Role.STUDENT:
            return self.filter(course__enrolments__student=user)
        if user.role == Role.PROFESSOR:
            return self.filter(course__professor=user)
        return self.none()

    def on_date(self, day: date) -> Self:
        return self.filter(weekday=day.weekday(), valid_from__lte=day, valid_to__gte=day)

    def for_display(self) -> Self:
        return self.select_related("course__professor", "course__programme", "room__building")


class TimetableSlot(models.Model):
    course = models.ForeignKey("courses.Course", on_delete=models.PROTECT, related_name="slots")
    room = models.ForeignKey("campus.Room", on_delete=models.PROTECT, related_name="slots")
    weekday = models.PositiveSmallIntegerField(_("weekday"), choices=Weekday)
    start = models.TimeField(_("start"))
    end = models.TimeField(_("end"))
    valid_from = models.DateField(_("valid from"))
    valid_to = models.DateField(_("valid to"))

    objects = TimetableSlotQuerySet.as_manager()

    class Meta:
        indexes: ClassVar = [models.Index(fields=["weekday", "start"], name="slot_weekday_start")]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F("start")), name="slot_ends_after_start"
            ),
            models.CheckConstraint(
                condition=models.Q(weekday__gte=0, weekday__lte=6), name="slot_weekday_0_to_6"
            ),
            models.CheckConstraint(
                condition=models.Q(valid_to__gte=models.F("valid_from")), name="slot_valid_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.course_id} weekday {self.weekday} {self.start}-{self.end}"

    def clean(self) -> None:
        """Refuse a double-booked room. Admin edit pages (M7) must call full_clean()."""
        needed = (self.room_id, self.weekday, self.start, self.end, self.valid_from, self.valid_to)
        if any(value is None for value in needed):
            return  # the field errors already explain it
        clashes = TimetableSlot.objects.filter(
            room_id=self.room_id,
            weekday=self.weekday,
            start__lt=self.end,
            end__gt=self.start,
            valid_from__lte=self.valid_to,
            valid_to__gte=self.valid_from,
        ).exclude(pk=self.pk)
        if clashes.exists():
            raise ValidationError({"room": _("This room is already booked at that time.")})
