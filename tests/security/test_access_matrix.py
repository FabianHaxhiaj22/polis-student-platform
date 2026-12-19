"""Access matrix: every URL x every kind of user -> expected status for a GET.

Deny by default. A URL whose row is missing, or whose row doesn't cover all six user kinds,
fails `test_every_url_has_a_complete_matrix_row`. Keep docs/SECURITY.md's table in step.

Legend: 200 page shown, 302 redirect, 403 forbidden, 405 method not allowed (POST-only).
Anonymous 302s must go to the login page (checked below).
"""

from collections.abc import Callable, Iterator

import pytest
from django.conf import settings
from django.shortcuts import resolve_url
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core.permissions import get_access_policy
from tests.conftest import USER_KINDS

ANON, STU, OSTU, PROF, OPROF, ADM = USER_KINDS

RESET_TOKEN_KWARGS = {"uidb64": "MQ", "token": "invalid-token"}

# url name -> (kwargs, {user kind: expected status})
MATRIX: dict[str, tuple[dict[str, str], dict[str, int]]] = {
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
) -> None:
    url = reverse(url_name, kwargs=kwargs)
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
