"""Access matrix: every URL x every kind of user -> expected status for a GET.

Deny by default. A URL whose row is missing, or whose row doesn't cover all six user kinds,
fails `test_every_url_has_a_complete_matrix_row`. Keep docs/SECURITY.md's table in step.

Legend: 200 page shown, 302 redirect, 403 forbidden, 405 method not allowed (POST-only).
Anonymous 302s must go to the login page (checked below).

Professors and admins are signed in with MFA verified here (see conftest). What they get
*before* their MFA step is tested below: every URL outside MFA_OPEN redirects them to MFA.
"""

from collections.abc import Callable, Iterator

import pytest
from django.conf import settings
from django.shortcuts import resolve_url
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.accounts.models import Role, User
from apps.core.permissions import get_access_policy
from apps.courses.signing import make_file_token
from tests.conftest import USER_KINDS
from tests.factories import (
    CourseFactory,
    EnrolmentFactory,
    MaterialFactory,
    RoomFactory,
    StudentFactory,
)
from tests.helpers import give_authenticator

ANON, STU, OSTU, PROF, OPROF, ADM = USER_KINDS

# Kwargs that name a database object are written as "<room>" etc. and filled in per test.
ROOM_ID = "<room>"
BUILDING_ID = "<building>"
FLOOR_NO = "<floor>"
COURSE_ID = "<course>"
MATERIAL_ID = "<material>"
FILE_TOKEN = "<token>"  # a download link made for the `student` fixture
OBJECT_KWARGS = {ROOM_ID, BUILDING_ID, FLOOR_NO, COURSE_ID, MATERIAL_ID, FILE_TOKEN}

RESET_TOKEN_KWARGS = {"uidb64": "MQ", "token": "invalid-token"}

# url name -> (kwargs, {user kind: expected status})
MATRIX: dict[str, tuple[dict[str, str], dict[str, int]]] = {
    # Today and week: students and professors only (an admin edits timetables in M7).
    "timetable:today": (
        {},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 403},
    ),
    "timetable:week": (
        {},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 403},
    ),
    # Campus map: rooms are campus data, open to every signed-in user.
    "campus:map": ({}, {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200}),
    "campus:floor": (
        {"pk": BUILDING_ID, "floor": FLOOR_NO},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
    "campus:room": (
        {"pk": ROOM_ID},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
    # Courses and materials: the enrolled student and the course's own professor only. Another
    # course's page is 404 (its existence stays hidden); its material link is 403. Admins: 403.
    "courses:list": (
        {},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 403},
    ),
    "courses:detail": (
        {"pk": COURSE_ID},
        {ANON: 302, STU: 200, OSTU: 404, PROF: 200, OPROF: 404, ADM: 403},
    ),
    # Sends the user on to a short-lived signed download link, or 403.
    "courses:material": (
        {"pk": MATERIAL_ID},
        {ANON: 302, STU: 302, OSTU: 403, PROF: 302, OPROF: 403, ADM: 403},
    ),
    # The signed link, made here for the enrolled student: nobody else may use it.
    "courses:material_file": (
        {"token": FILE_TOKEN},
        {ANON: 302, STU: 200, OSTU: 403, PROF: 403, OPROF: 403, ADM: 403},
    ),
    # Upload form: the course's own professor only; another professor gets 404 (not their course).
    "courses:material_upload": (
        {"pk": COURSE_ID},
        {ANON: 302, STU: 403, OSTU: 403, PROF: 200, OPROF: 404, ADM: 403},
    ),
    # POST only (a GET is 405 for professors). Students and admins are refused first.
    "courses:material_delete": (
        {"pk": MATERIAL_ID},
        {ANON: 302, STU: 403, OSTU: 403, PROF: 405, OPROF: 405, ADM: 403},
    ),
    "core:health": ({}, {ANON: 200, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200}),
    "core:home": ({}, {ANON: 302, STU: 302, OSTU: 302, PROF: 302, OPROF: 302, ADM: 302}),
    "core:student_dashboard": (
        {},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 403, OPROF: 403, ADM: 403},
    ),
    "core:professor_dashboard": (
        {},
        {ANON: 302, STU: 403, OSTU: 403, PROF: 200, OPROF: 200, ADM: 403},
    ),
    "core:staff_dashboard": (
        {},
        {ANON: 302, STU: 403, OSTU: 403, PROF: 403, OPROF: 403, ADM: 200},
    ),
    # Signed-in users are sent on to their dashboard.
    "accounts:login": ({}, {ANON: 200, STU: 302, OSTU: 302, PROF: 302, OPROF: 302, ADM: 302}),
    # POST only, for everyone (an expired session can still press "Log out").
    "accounts:logout": ({}, {ANON: 405, STU: 405, OSTU: 405, PROF: 405, OPROF: 405, ADM: 405}),
    # Any signed-in user: shows whether MFA is on (students may set it up from here).
    "accounts:mfa": ({}, {ANON: 302, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200}),
    # Users with MFA already set up are sent on (to the overview); others see the QR code.
    "accounts:mfa_setup": (
        {},
        {ANON: 302, STU: 200, OSTU: 200, PROF: 302, OPROF: 302, ADM: 302},
    ),
    # Already verified, or no MFA to verify: sent on to their landing page.
    "accounts:mfa_verify": (
        {},
        {ANON: 302, STU: 302, OSTU: 302, PROF: 302, OPROF: 302, ADM: 302},
    ),
    # Needs MFA set up: students without it are sent to setup.
    "accounts:mfa_recovery_codes": (
        {},
        {ANON: 302, STU: 302, OSTU: 302, PROF: 200, OPROF: 200, ADM: 200},
    ),
    # Admin only (a POST resets another user's MFA).
    "account_admin:mfa_reset": (
        {},
        {ANON: 302, STU: 403, OSTU: 403, PROF: 403, OPROF: 403, ADM: 200},
    ),
    "accounts:password_reset": (
        {},
        {ANON: 200, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
    "accounts:password_reset_done": (
        {},
        {ANON: 200, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
    "accounts:password_reset_confirm": (
        RESET_TOKEN_KWARGS,
        {ANON: 200, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
    "accounts:password_reset_complete": (
        {},
        {ANON: 200, STU: 200, OSTU: 200, PROF: 200, OPROF: 200, ADM: 200},
    ),
}

CASES = [
    (url_name, kwargs, kind, expected)
    for url_name, (kwargs, row) in MATRIX.items()
    for kind, expected in row.items()
]


@pytest.fixture
def object_kwargs(student: User, professor: User) -> dict[str, int | str]:
    room = RoomFactory(floor=1)
    course = CourseFactory(professor=professor)
    EnrolmentFactory(student=student, course=course)
    material = MaterialFactory(course=course)
    return {
        ROOM_ID: room.pk,
        BUILDING_ID: room.building_id,
        FLOOR_NO: room.floor,
        COURSE_ID: course.pk,
        MATERIAL_ID: material.pk,
        FILE_TOKEN: make_file_token(material, student),
    }


def url_for(url_name: str, kwargs: dict[str, str], objects: dict[str, int | str]) -> str:
    return reverse(url_name, kwargs={k: objects.get(v, v) for k, v in kwargs.items()})


def _named_patterns(
    patterns: list[URLPattern | URLResolver], namespace: str = ""
) -> Iterator[tuple[str, URLPattern]]:
    for entry in patterns:
        if isinstance(entry, URLResolver):
            child_ns = f"{namespace}{entry.namespace}:" if entry.namespace else namespace
            yield from _named_patterns(entry.url_patterns, child_ns)
        else:
            yield f"{namespace}{entry.name}" if entry.name else "", entry


@pytest.mark.parametrize(("url_name", "kwargs", "kind", "expected"), CASES)
@pytest.mark.django_db
def test_access_matrix(
    client_for: Callable[[str], Client],
    url_name: str,
    kwargs: dict[str, str],
    kind: str,
    expected: int,
    object_kwargs: dict[str, int | str],
) -> None:
    url = url_for(url_name, kwargs, object_kwargs)
    response = client_for(kind).get(url)

    assert response.status_code == expected, f"{kind} GET {url}"
    if kind == ANON and expected == 302:
        assert response["Location"].startswith(resolve_url(settings.LOGIN_URL))


def test_every_url_has_a_complete_matrix_row() -> None:
    problems = []
    for name, pattern in _named_patterns(get_resolver().url_patterns):
        label = name or str(pattern.pattern)
        if name not in MATRIX:
            problems.append(f"{label}: no row")
        elif set(MATRIX[name][1]) != set(USER_KINDS):
            problems.append(f"{label}: row must cover {USER_KINDS}")
    assert not problems, "Access matrix incomplete: " + "; ".join(problems)


def test_every_view_declares_an_access_policy() -> None:
    undeclared = [
        name or str(pattern.pattern)
        for name, pattern in _named_patterns(get_resolver().url_patterns)
        if get_access_policy(pattern.callback) is None
    ]
    assert not undeclared, f"Views without a permission policy: {undeclared}"


def test_anonymous_users_reach_only_login_reset_and_health() -> None:
    """The anonymous column allows nothing beyond the pages a signed-out person needs."""
    allowed = {
        "core:health",
        "accounts:login",
        "accounts:password_reset",
        "accounts:password_reset_done",
        "accounts:password_reset_confirm",
        "accounts:password_reset_complete",
    }
    reachable = {name for name, (_, row) in MATRIX.items() if row[ANON] == 200}
    assert reachable == allowed


# Pages a signed-in user who still owes the MFA step may reach: public pages with no user data,
# logout, and the MFA steps themselves. Login answers 302 (to the landing page, which is gated).
MFA_OPEN = {
    "core:health",
    "accounts:login",
    "accounts:logout",
    "accounts:password_reset",
    "accounts:password_reset_done",
    "accounts:password_reset_confirm",
    "accounts:password_reset_complete",
    "accounts:mfa_setup",
    "accounts:mfa_verify",
}
GATED = [name for name in MATRIX if name not in MFA_OPEN]


@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.ADMIN])
@pytest.mark.parametrize("url_name", GATED)
@pytest.mark.django_db
def test_staff_without_mfa_setup_reach_no_page(
    client: Client, role: Role, url_name: str, object_kwargs: dict[str, int | str]
) -> None:
    client.force_login(StudentFactory(role=role))  # password step only, MFA never set up

    response = client.get(url_for(url_name, MATRIX[url_name][0], object_kwargs))

    assert response.status_code == 302, url_name
    assert response["Location"].startswith(reverse("accounts:mfa_setup"))


@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.ADMIN, Role.STUDENT])
@pytest.mark.parametrize("url_name", GATED)
@pytest.mark.django_db
def test_users_with_mfa_but_no_code_this_session_reach_no_page(
    client: Client, role: Role, url_name: str, object_kwargs: dict[str, int | str]
) -> None:
    user = StudentFactory(role=role)
    give_authenticator(user)  # a student who switched MFA on is held to it too
    client.force_login(user)

    response = client.get(url_for(url_name, MATRIX[url_name][0], object_kwargs))

    assert response.status_code == 302, url_name
    assert response["Location"].startswith(reverse("accounts:mfa_verify"))


def test_only_the_mfa_steps_are_exempt_from_the_mfa_check() -> None:
    exempt = {
        name
        for name, pattern in _named_patterns(get_resolver().url_patterns)
        if getattr(get_access_policy(pattern.callback), "mfa_exempt", False)
    }
    assert exempt == {"accounts:mfa_setup", "accounts:mfa_verify"}
