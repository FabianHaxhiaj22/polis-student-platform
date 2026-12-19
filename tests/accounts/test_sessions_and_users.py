import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import Role, User
from config.settings import production
from tests.factories import StudentFactory


def test_sessions_time_out_after_30_idle_minutes() -> None:
    assert settings.SESSION_COOKIE_AGE == 30 * 60
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    assert settings.SESSION_EXPIRE_AT_BROWSER_CLOSE is True
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"


def test_production_cookies_are_secure_by_default() -> None:
    assert production.SESSION_COOKIE_SECURE is True
    assert production.CSRF_COOKIE_SECURE is True


def test_reset_links_expire_after_an_hour() -> None:
    assert settings.PASSWORD_RESET_TIMEOUT == 60 * 60


@pytest.mark.django_db
def test_create_user_normalises_email_and_defaults_to_student() -> None:
    user = User.objects.create_user("  Ana.Test@Polis-Test.EXAMPLE ", "Ana Test", "x" * 16)
    assert user.email == "ana.test@polis-test.example"
    assert user.role == Role.STUDENT
    assert user.mfa_enabled is False
    assert user.check_password("x" * 16)


@pytest.mark.django_db
def test_createsuperuser_makes_an_admin_role_account() -> None:
    user = User.objects.create_superuser("root@polis-test.example", "Root", "y" * 16)
    assert user.role == Role.ADMIN


@pytest.mark.django_db
def test_emails_are_unique_ignoring_case() -> None:
    StudentFactory(email="same@polis-test.example")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(email="SAME@polis-test.example", name="Dup", password="!")])


@pytest.mark.django_db
def test_database_refuses_an_unknown_role() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create(
            [User(email="r@polis-test.example", name="R", role="superuser", password="!")]
        )


@pytest.mark.django_db
def test_create_user_validates_fields() -> None:
    with pytest.raises(ValidationError):
        User.objects.create_user("not-an-email", "Bad", "z" * 16)
