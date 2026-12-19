"""Access matrix: every URL, every kind of user, the expected status.

Deny by default: a URL with no row here fails `test_every_url_has_a_matrix_row`.
M1 adds the user fixtures (student, other_student, professor, other_professor, admin_user);
until then only anonymous access exists.
"""

from collections.abc import Iterator

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core.permissions import ACCESS_ATTR

# (url name, kwargs, user fixture, expected status)
MATRIX: list[tuple[str, dict[str, object], str, int]] = [
    ("core:health", {}, "anonymous", 200),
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


@pytest.mark.parametrize(("url_name", "kwargs", "user", "expected"), MATRIX)
@pytest.mark.django_db
def test_access_matrix(
    client: Client, url_name: str, kwargs: dict[str, object], user: str, expected: int
) -> None:
    assert user == "anonymous", "user fixtures arrive at M1"
    response = client.get(reverse(url_name, kwargs=kwargs))
    assert response.status_code == expected


def test_every_url_has_a_matrix_row() -> None:
    covered = {row[0] for row in MATRIX}
    missing = [
        name or str(pattern.pattern)
        for name, pattern in _named_patterns(get_resolver().url_patterns)
        if name not in covered
    ]
    assert not missing, f"URLs without an access-matrix row: {missing}"


def test_every_view_declares_an_access_policy() -> None:
    undeclared = [
        name or str(pattern.pattern)
        for name, pattern in _named_patterns(get_resolver().url_patterns)
        if not hasattr(pattern.callback, ACCESS_ATTR)
    ]
    assert not undeclared, f"Views without a permission decorator: {undeclared}"
