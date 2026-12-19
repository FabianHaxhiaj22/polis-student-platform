"""Shared fixtures: one user per kind in the access matrix.

M2 adds MFA: professor and admin fixtures will then log in with MFA verified through a helper
in tests/helpers.py. Ownership links (enrolments, courses) arrive with the M3 data model.
"""

from collections.abc import Callable

import pytest
from django.test import Client

from apps.accounts.models import User

from .factories import AdminFactory, ProfessorFactory, StudentFactory

USER_KINDS = (
    "anonymous",
    "student",
    "other_student",
    "professor",
    "other_professor",
    "admin_user",
)


@pytest.fixture
def student(db: None) -> User:
    return StudentFactory(name="Student A")


@pytest.fixture
def other_student(db: None) -> User:
    return StudentFactory(name="Student B")


@pytest.fixture
def professor(db: None) -> User:
    return ProfessorFactory(name="Professor A")


@pytest.fixture
def other_professor(db: None) -> User:
    return ProfessorFactory(name="Professor B")


@pytest.fixture
def admin_user(db: None) -> User:
    return AdminFactory(name="Admin A")


@pytest.fixture
def client_for(request: pytest.FixtureRequest, client: Client) -> Callable[[str], Client]:
    """Return a test client signed in as the given user kind (or anonymous)."""

    def make(kind: str) -> Client:
        if kind != "anonymous":
            client.force_login(request.getfixturevalue(kind))
        return client

    return make
