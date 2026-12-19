"""Fill a demo install with an invented university (see apps/courses/demo_seed.py).

    uv run python manage.py seed_demo
    docker compose exec app python manage.py seed_demo

Run create_demo_accounts first so the demo student and professor get courses, a timetable and
grades. Safe to run again. Runs only when DEMO_MODE is on.
"""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.campus.models import Building, Room
from apps.courses import demo_seed
from apps.courses.models import Announcement, Course, Enrolment, Material, Programme
from apps.grades.models import Grade
from apps.timetable.models import TimetableSlot

COUNTED = (
    Building,
    Room,
    Programme,
    Course,
    Enrolment,
    TimetableSlot,
    Material,
    Announcement,
    Grade,
)


class Command(BaseCommand):
    help = "Create the invented demo university (DEMO_MODE only). Safe to run again."

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEMO_MODE:
            raise CommandError("Refused: DEMO_MODE is off, so this isn't a demo install.")
        with transaction.atomic():
            demo_seed.build_demo(timezone.localdate())

        self.stdout.write("Demo data is ready:")
        for role in (Role.PROFESSOR, Role.STUDENT):
            self.stdout.write(f"  {role.label}s: {User.objects.filter(role=role).count()}")
        for model in COUNTED:
            label = str(model._meta.verbose_name_plural)
            self.stdout.write(f"  {label}: {model.objects.count()}")
        self._show_demo_timetable()

    def _show_demo_timetable(self) -> None:
        slots = (
            TimetableSlot.objects.filter(course__enrolments__student__email=demo_seed.DEMO_STUDENT)
            .select_related("course", "room")
            .order_by("weekday", "start")
        )
        if not slots:
            self.stdout.write(
                "\nNo demo student yet: run create_demo_accounts, then seed_demo again."
            )
            return
        self.stdout.write(f"\nTimetable of {demo_seed.DEMO_STUDENT}:")
        for slot in slots:
            self.stdout.write(
                f"  {slot.get_weekday_display():<10} {slot.start:%H:%M}-{slot.end:%H:%M}  "
                f"{slot.room.code}  {slot.course.code} {slot.course.title}"
            )
