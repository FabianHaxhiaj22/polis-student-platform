"""Weekly teaching slots. Times are local wall-clock times (Europe/Tirane), not UTC."""

from typing import ClassVar

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class Weekday(models.IntegerChoices):
    """Same numbers as `date.weekday()`."""

    MONDAY = 0, _("Monday")
    TUESDAY = 1, _("Tuesday")
    WEDNESDAY = 2, _("Wednesday")
    THURSDAY = 3, _("Thursday")
    FRIDAY = 4, _("Friday")
    SATURDAY = 5, _("Saturday")
    SUNDAY = 6, _("Sunday")


class TimetableSlot(models.Model):
    course = models.ForeignKey("courses.Course", on_delete=models.PROTECT, related_name="slots")
    room = models.ForeignKey("campus.Room", on_delete=models.PROTECT, related_name="slots")
    weekday = models.PositiveSmallIntegerField(_("weekday"), choices=Weekday)
    start = models.TimeField(_("start"))
    end = models.TimeField(_("end"))
    valid_from = models.DateField(_("valid from"))
    valid_to = models.DateField(_("valid to"))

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
