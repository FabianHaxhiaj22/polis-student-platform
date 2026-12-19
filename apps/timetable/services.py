"""Timetable reads. Everything goes through `visible_to`, so a user only gets their own lessons."""

from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib.auth.base_user import AbstractBaseUser

from .models import TimetableSlot

WEEKDAYS_SHOWN = 5  # Monday to Friday; Saturday and Sunday appear only when a lesson is there


@dataclass(frozen=True)
class DayLessons:
    day: date
    lessons: list[TimetableSlot]


def lessons_on(user: AbstractBaseUser, day: date) -> list[TimetableSlot]:
    # distinct(): a join through enrolments must never repeat a lesson.
    return list(
        TimetableSlot.objects.visible_to(user)
        .on_date(day)
        .for_display()
        .distinct()
        .order_by("start", "room__code")
    )


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_of(user: AbstractBaseUser, any_day: date) -> tuple[date, list[DayLessons]]:
    """The Monday of that week and its days, each with that day's lessons."""
    monday = monday_of(any_day)
    days = [DayLessons(monday + timedelta(days=i), []) for i in range(7)]
    for entry in days:
        entry.lessons.extend(lessons_on(user, entry.day))
    shown = [d for i, d in enumerate(days) if i < WEEKDAYS_SHOWN or d.lessons]
    return monday, shown
