"""Builds the demo university for `manage.py seed_demo`. Synthetic data only.

Safe to run again: every row is looked up by a natural key first, and grades, files and rows
someone edited are left alone. Seeded people get no password, so they can't log in; the three
demo accounts (create_demo_accounts) are linked in when they exist."""

import random
from datetime import date, time

from apps.accounts.models import Role, User
from apps.campus.models import Building, Room
from apps.core.audit import AuditAction, log_event
from apps.grades.models import Grade
from apps.grades.services import record_grade
from apps.timetable.models import TimetableSlot

from .models import Course, Enrolment, Programme, Source
from .services import import_from
from .sources.seed import BUILDINGS, PROGRAMMES, SEED, SeedSource

PROFESSOR_COUNT = 6
STUDENT_COUNT = 40
DEMO_STUDENT = "student@polis-demo.example"
DEMO_PROFESSOR = "professor@polis-demo.example"
# The demo professor takes these: one in the demo student's programme, one outside it.
DEMO_PROFESSOR_COURSES = (0, 7)  # positions in the list of all courses

FIRST_NAMES = (
    "Ana", "Ardit", "Arta", "Besnik", "Blerta", "Dorian", "Elira", "Enea", "Erjon", "Genta",
    "Ilir", "Jonida", "Klea", "Klevis", "Luan", "Megi", "Nertila", "Orges", "Rina", "Sokol",
)  # fmt: skip
LAST_NAMES = (
    "Hoxha", "Shehu", "Kola", "Dervishi", "Leka", "Marku", "Gjoka", "Prifti", "Bardhi",
    "Kurti", "Meta", "Deda", "Cela", "Basha", "Zeneli",
)  # fmt: skip

SLOT_TIMES = (
    (time(8, 0), time(9, 30)),
    (time(9, 45), time(11, 15)),
    (time(11, 30), time(13, 0)),
    (time(14, 0), time(15, 30)),
    (time(15, 45), time(17, 15)),
)
WEEKDAYS = range(5)  # Monday to Friday
SLOTS_PER_COURSE = 2


def semester_of(today: date) -> tuple[int, date, date]:
    """(semester, first day, last day) of the running or, in summer, the coming semester."""
    year = today.year
    if date(year, 2, 16) <= today <= date(year, 7, 15):
        return 2, date(year, 2, 16), date(year, 7, 15)
    start = year - 1 if today <= date(year, 2, 15) else year
    return 1, date(start, 10, 1), date(start + 1, 2, 15)


def build_demo(today: date) -> None:
    rooms = _campus()
    for name, faculty, year, _courses in PROGRAMMES:
        Programme.objects.get_or_create(name=name, year=year, defaults={"faculty": faculty})
    professors, students = _people()
    codes = [code for *_, courses in PROGRAMMES for code, _title in courses]
    teachers = {code: professors[i % PROFESSOR_COUNT].email for i, code in enumerate(codes)}
    if User.objects.filter(email=DEMO_PROFESSOR, role=Role.PROFESSOR, is_active=True).exists():
        for position in DEMO_PROFESSOR_COURSES:
            teachers[codes[position]] = DEMO_PROFESSOR

    semester, first_day, last_day = semester_of(today)
    import_from(SeedSource(semester, teachers))
    by_code = {c.code: c for c in Course.objects.filter(source=Source.SEED, code__in=codes)}
    courses = [by_code[code] for code in codes]

    _timetable(courses, rooms, first_day, last_day)
    demo_student = User.objects.filter(email=DEMO_STUDENT, role=Role.STUDENT).first()
    _enrol_and_grade(students, demo_student)


def _campus() -> list[Room]:
    rooms = []
    for building_name, specs in BUILDINGS.items():
        building, _ = Building.objects.get_or_create(name=building_name)
        for index, (code, floor, capacity) in enumerate(specs):
            room, _ = Room.objects.get_or_create(
                building=building,
                code=code,
                defaults={
                    "floor": floor,
                    "capacity": capacity,
                    "map_x": 15 + 23 * (index % 4),  # a simple grid until real floor plans
                    "map_y": 25 + 35 * (floor - 1),
                },
            )
            rooms.append(room)
    return rooms


def _people() -> tuple[list[User], list[User]]:
    rng = random.Random(f"{SEED}:people")  # noqa: S311  # nosec B311
    pairs = [(first, last) for first in FIRST_NAMES for last in LAST_NAMES]
    people = []
    for index, (first, last) in enumerate(rng.sample(pairs, PROFESSOR_COUNT + STUDENT_COUNT)):
        role = Role.PROFESSOR if index < PROFESSOR_COUNT else Role.STUDENT
        email = f"{first}.{last}@polis-demo.example".lower()
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(email, f"{first} {last}", None, role=role)
            log_event(
                AuditAction.USER_CREATED,
                target=user,
                after={"role": role.value, "source": "seed_demo"},
            )
        people.append(user)
    return people[:PROFESSOR_COUNT], people[PROFESSOR_COUNT:]


def _timetable(courses: list[Course], rooms: list[Room], first_day: date, last_day: date) -> None:
    """Two slots a week per course, with no room, professor or programme clash.

    The plan is worked out the same way whether or not the demo professor exists yet."""
    rng = random.Random(f"{SEED}:timetable")  # noqa: S311  # nosec B311
    blocks = [(day, times) for day in WEEKDAYS for times in SLOT_TIMES]
    busy: set[tuple[object, ...]] = set()  # (who, weekday, start)
    for position, course in enumerate(courses):
        who = [("programme", course.programme_id), ("professor", position % PROFESSOR_COUNT)]
        if position in DEMO_PROFESSOR_COURSES:
            who.append(("professor", "demo"))
        days: set[int] = set()
        for day, (start, end) in rng.sample(blocks, len(blocks)):
            if len(days) == SLOTS_PER_COURSE:
                break
            if day in days or any((key, day, start) in busy for key in who):
                continue
            free = [r for r in rooms if (("room", r.pk), day, start) not in busy]
            room = rng.choice(free) if free else None
            if room is None:
                continue
            days.add(day)
            busy.update((key, day, start) for key in [*who, ("room", room.pk)])
            if not TimetableSlot.objects.filter(course=course, weekday=day, start=start).exists():
                slot = TimetableSlot(
                    course=course,
                    room=room,
                    weekday=day,
                    start=start,
                    end=end,
                    valid_from=first_day,
                    valid_to=last_day,
                )
                slot.full_clean()
                slot.save()


def _enrol_and_grade(students: list[User], demo_student: User | None) -> None:
    """Each student takes the four courses of one programme and has some grades."""
    everyone = [(student, i % len(PROGRAMMES)) for i, student in enumerate(students)]
    if demo_student is not None:
        everyone.append((demo_student, 0))
    for student, programme_index in everyone:
        for code, _title in PROGRAMMES[programme_index][3]:
            course = Course.objects.select_related("professor").get(source=Source.SEED, code=code)
            enrolment, _ = Enrolment.objects.get_or_create(student=student, course=course)
            rng = random.Random(f"{SEED}:grades:{student.email}:{code}")  # noqa: S311  # nosec B311
            _grade_once(enrolment, Grade.Component.MIDTERM, rng.randint(45, 100))
            if rng.random() < 0.5:
                _grade_once(enrolment, Grade.Component.PROJECT, rng.randint(55, 100))


def _grade_once(enrolment: Enrolment, component: str, score: int) -> None:
    if not enrolment.grades.filter(component=component).exists():
        record_grade(
            enrolment,
            component,
            score,
            entered_by=enrolment.course.professor,
            actor=None,
            source="seed_demo",
        )
