"""Shared fixtures: one user per kind in the access matrix.

Professors and admins must use MFA, so `client_for` signs them in with MFA already verified
(tests/helpers.py). Tests about the MFA step itself build their own clients.
Ownership links (enrolments, courses) arrive with the M3 data model.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from django.conf import LazySettings
from django.test import Client

from apps.accounts.mfa import mfa_required
from apps.accounts.models import User

from .factories import AdminFactory, ProfessorFactory, StudentFactory
from .helpers import login_with_mfa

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
        if kind == "anonymous":
            return client
        user = request.getfixturevalue(kind)
        if mfa_required(user):
            login_with_mfa(client, user)
        else:
            client.force_login(user)
        return client

    return make


@pytest.fixture(autouse=True)
def _media_in_tmp(settings: LazySettings, tmp_path: Path) -> None:
    """Files written by tests (uploads, seed materials) never land in the repo."""
    settings.MEDIA_ROOT = tmp_path / "media"
