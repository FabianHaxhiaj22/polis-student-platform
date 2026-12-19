"""Builds the demo university for `manage.py seed_demo`. Synthetic data only.

Safe to run again: every row is looked up first, so nothing is duplicated. Grades, files,
rooms and lessons someone changed are left alone; seeded course, material and announcement
texts (and who teaches a seeded course) are reset to the seed's values.

Seeded people get no password, so they can't log in; the three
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
        per_floor: dict[int, int] = {}
        for code, floor, capacity in specs:
            pin_index = per_floor.get(floor, 0)
            per_floor[floor] = pin_index + 1
            pin_column = pin_index // 2  # two rooms (above and below the corridor) per column
            room, _ = Room.objects.get_or_create(
                building=building,
                code=code,
                defaults={
                    "floor": floor,
                    "capacity": capacity,
                    "map_x": min(
                        14 + 24 * pin_column, 90
                    ),  # rooms sit along a corridor at mid-height
                    "map_y": 24 if pin_index % 2 == 0 else 76,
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


def _who(slot_course: Course, room_id: int, position: int | None) -> set[tuple[str, object]]:
    """Everything a lesson occupies. Seed courses also count their seeded professor group, so
    the plan is the same whether or not the demo professor exists yet."""
    keys: set[tuple[str, object]] = {
        ("room", room_id),
        ("programme", slot_course.programme_id),
        ("professor", slot_course.professor_id),
    }
    if position is not None:
        keys.add(("group", position % PROFESSOR_COUNT))
        if position in DEMO_PROFESSOR_COURSES:
            keys.add(("group", "demo"))
    return keys


def _timetable(courses: list[Course], rooms: list[Room], first_day: date, last_day: date) -> None:
    """Give each course two lessons a week this semester, with no room, professor or programme
    clash. Lessons already there (moved or added by someone) are kept and planned around."""
    rng = random.Random(f"{SEED}:timetable:{first_day}")  # noqa: S311  # nosec B311
    blocks = [(day, times) for day in WEEKDAYS for times in SLOT_TIMES]
    positions = {course.pk: index for index, course in enumerate(courses)}
    existing = list(
        TimetableSlot.objects.filter(
            valid_from__lte=last_day, valid_to__gte=first_day
        ).select_related("course")
    )
    placed = [
        (_who(s.course, s.room_id, positions.get(s.course_id)), s.weekday, s.start, s.end)
        for s in existing
    ]

    def taken(keys: set[tuple[str, object]], day: int, start: time, end: time) -> bool:
        return any(
            day == other_day and start < other_end and other_start < end and keys & other
            for other, other_day, other_start, other_end in placed
        )

    for position, course in enumerate(courses):
        days = {s.weekday for s in existing if s.course_id == course.pk}
        missing = SLOTS_PER_COURSE - sum(1 for s in existing if s.course_id == course.pk)
        for day, (start, end) in rng.sample(blocks, len(blocks)):
            if missing <= 0:
                break
            free = [
                room
                for room in rooms
                if not taken(_who(course, room.pk, position), day, start, end)
            ]
            if day in days or not free:
                continue
            room = rng.choice(free)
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
            placed.append((_who(course, room.pk, position), day, start, end))
            days.add(day)
            missing -= 1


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
