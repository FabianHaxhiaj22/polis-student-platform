import pytest
from django.contrib.auth.hashers import make_password
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from config.settings import base as base_settings
from tests.factories import TEST_PASSWORD, StudentFactory
from tests.helpers import current_code, give_authenticator

LOGIN = reverse("accounts:login")
GENERIC_ERROR = b"Please enter a correct"


def login(client: Client, email: str, password: str = TEST_PASSWORD, **extra: str):
    return client.post(LOGIN, {"username": email, "password": password}, **extra)


@pytest.mark.django_db
def test_student_login_lands_on_own_dashboard(client: Client) -> None:
    user = StudentFactory()

    response = login(client, user.email, follow=True)

    assert response.redirect_chain[-1][0] == reverse("core:student_dashboard")
    assert response.status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "dashboard"),
    [(Role.PROFESSOR, "core:professor_dashboard"), (Role.ADMIN, "core:staff_dashboard")],
)
def test_staff_login_needs_the_mfa_code_before_the_dashboard(
    client: Client, role: Role, dashboard: str
) -> None:
    user = StudentFactory(role=role)
    device = give_authenticator(user)

    response = login(client, user.email, follow=True)
    assert response.redirect_chain[-1][0].startswith(reverse("accounts:mfa_verify"))
    assert client.get(reverse(dashboard)).status_code == 302  # still blocked

    response = client.post(
        response.redirect_chain[-1][0], {"code": current_code(device)}, follow=True
    )
    assert response.redirect_chain[-1][0] == reverse(dashboard)
    assert response.status_code == 200


@pytest.mark.django_db
def test_login_email_is_case_insensitive(client: Client, student: User) -> None:
    response = login(client, f"  {student.email.upper()} ")
    assert response.status_code == 302
    assert client.session["_auth_user_id"] == str(student.pk)


@pytest.mark.django_db
def test_wrong_password_and_unknown_email_get_the_same_generic_error(
    client: Client, student: User
) -> None:
    wrong_password = login(client, student.email, "not-the-password")
    unknown = login(client, "nobody@polis-test.example")

    for response in (wrong_password, unknown):
        assert response.status_code == 200
        assert GENERIC_ERROR in response.content
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_inactive_user_cannot_log_in_and_gets_the_generic_error(client: Client) -> None:
    user = StudentFactory(is_active=False)
    response = login(client, user.email)
    assert response.status_code == 200
    assert GENERIC_ERROR in response.content
    assert b"inactive" not in response.content.lower()


@pytest.mark.django_db
def test_session_key_rotates_on_login(client: Client, student: User) -> None:
    client.get(LOGIN)
    session = client.session
    session["visited"] = True
    session.save()
    before = session.session_key

    login(client, student.email)

    assert client.session.session_key != before


@pytest.mark.django_db
def test_logout_with_an_expired_session_just_goes_to_login(client: Client) -> None:
    """Regression: logout required login, so this bounced through login to a GET (405)."""
    response = client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert response["Location"] == LOGIN
    assert not AuditLog.objects.filter(action=AuditAction.LOGOUT).exists()


@pytest.mark.django_db
def test_logout_is_post_only_ends_session_and_is_audited(client: Client, student: User) -> None:
    client.force_login(student)
    assert client.get(reverse("accounts:logout")).status_code == 405

    response = client.post(reverse("accounts:logout"))

    assert response.status_code == 302
    assert response["Location"] == LOGIN
    assert "_auth_user_id" not in client.session
    entry = AuditLog.objects.get(action=AuditAction.LOGOUT)
    assert entry.actor == student


@pytest.mark.django_db
def test_successful_login_writes_one_audit_entry_with_ip(client: Client, student: User) -> None:
    login(client, student.email, REMOTE_ADDR="203.0.113.7")

    entry = AuditLog.objects.get(action=AuditAction.LOGIN)
    assert entry.actor == student
    assert entry.target_type == "accounts.user"
    assert entry.target_id == str(student.pk)
    assert entry.ip == "203.0.113.7"


@pytest.mark.django_db
def test_failed_login_is_audited_without_storing_the_typed_text(
    client: Client, student: User
) -> None:
    login(client, student.email, "not-the-password")
    login(client, "typo-or-password@polis-test.example", "x")

    known, unknown = AuditLog.objects.filter(action=AuditAction.LOGIN_FAILED).order_by("id")
    assert known.actor is None
    assert known.target_id == str(student.pk)
    assert unknown.target_id == ""
    for entry in (known, unknown):
        assert entry.before is None
        assert entry.after is None


@pytest.mark.django_db
def test_login_redirect_ignores_external_next(client: Client, student: User) -> None:
    response = client.post(
        f"{LOGIN}?next=https://evil.example/",
        {"username": student.email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 302
    assert "evil.example" not in response["Location"]


def test_argon2id_is_the_password_hasher_outside_tests() -> None:
    assert base_settings.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")
    with override_settings(PASSWORD_HASHERS=base_settings.PASSWORD_HASHERS):
        assert make_password("any-password-at-all").startswith("argon2$argon2id$")
