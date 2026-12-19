"""Admin MFA reset (web page and `reset_mfa` command): removes the authenticator and recovery
codes and lifts both the MFA lock and the password lockout."""

from io import StringIO

import pytest
from django.conf import LazySettings
from django.core.management import CommandError, call_command
from django.http import HttpResponse
from django.test import Client, RequestFactory
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import mfa
from apps.accounts.models import RecoveryCode, User
from apps.core.audit import AuditAction, log_event
from apps.core.models import AuditLog
from tests.factories import TEST_PASSWORD, AdminFactory, ProfessorFactory
from tests.helpers import current_code, give_authenticator, login_with_mfa

RESET = reverse("account_admin:mfa_reset")
LOGIN = reverse("accounts:login")
SETUP = reverse("accounts:mfa_setup")
PROFESSOR_HOME = reverse("core:professor_dashboard")


def admin_client() -> tuple[Client, User]:
    admin = AdminFactory()
    client = Client()
    login_with_mfa(client, admin)
    return client, admin


def reset(client: Client, email: str, confirm: str = "RESET") -> HttpResponse:
    return client.post(RESET, {"email": email, "confirm": confirm})


def locked_professor() -> tuple[User, TOTPDevice]:
    professor = ProfessorFactory()
    device = give_authenticator(professor)
    RecoveryCode.objects.create(user=professor, code_hash="a" * 64)
    log_event(AuditAction.MFA_LOCKED, actor=professor, target=professor)
    return professor, device


def resets() -> list[AuditLog]:
    return list(AuditLog.objects.filter(action=str(AuditAction.MFA_RESET)))


@pytest.mark.django_db
def test_admin_reset_removes_authenticator_and_codes_and_is_audited() -> None:
    professor, _ = locked_professor()
    client, admin = admin_client()

    response = reset(client, professor.email.upper())

    assert response.status_code == 302
    professor.refresh_from_db()
    assert not professor.mfa_enabled
    assert not TOTPDevice.objects.filter(user=professor).exists()
    assert not RecoveryCode.objects.filter(user=professor).exists()
    [row] = resets()
    assert row.actor == admin
    assert row.target_id == str(professor.pk)
    assert row.after["via"] == "web"


@pytest.mark.django_db
def test_reset_user_must_set_up_again_even_in_an_open_session() -> None:
    professor = ProfessorFactory()
    theirs = Client()
    login_with_mfa(theirs, professor)
    assert theirs.get(PROFESSOR_HOME).status_code == 200
    client, _ = admin_client()

    reset(client, professor.email)

    response = theirs.get(PROFESSOR_HOME)
    assert response.status_code == 302
    assert response["Location"].startswith(SETUP)


@pytest.mark.django_db
def test_reset_lifts_the_mfa_lock_and_the_next_lock_starts_short_again(
    settings: LazySettings,
) -> None:
    professor, device = locked_professor()
    log_event(AuditAction.MFA_LOCKED, actor=professor, target=professor)
    assert mfa.locked_until(device) is not None
    client, _ = admin_client()

    reset(client, professor.email)

    new_device = give_authenticator(professor)
    assert mfa.locked_until(new_device) is None
    log_event(AuditAction.MFA_LOCKED, actor=professor, target=professor)
    until = mfa.locked_until(new_device)
    newest = AuditLog.objects.filter(action=str(AuditAction.MFA_LOCKED)).latest("created_at")
    assert until == newest.created_at + settings.MFA_LOCK_TIME


@pytest.mark.django_db
def test_reset_lifts_the_password_lockout() -> None:
    professor = ProfessorFactory()
    theirs = Client()
    for _ in range(5):
        theirs.post(LOGIN, {"username": professor.email, "password": "wrong-password"})
    right = {"username": professor.email, "password": TEST_PASSWORD}
    assert theirs.post(LOGIN, right).status_code == 429
    client, _ = admin_client()

    reset(client, professor.email)

    assert theirs.post(LOGIN, right).status_code == 302


@pytest.mark.django_db
def test_a_password_lockout_after_a_reset_is_audited_again() -> None:
    professor = ProfessorFactory()
    theirs = Client()
    wrong = {"username": professor.email, "password": "wrong-password"}
    lockouts = AuditLog.objects.filter(action=str(AuditAction.LOCKOUT), target_id=str(professor.pk))
    for _ in range(6):
        theirs.post(LOGIN, wrong)
    assert lockouts.count() == 1
    client, _admin = admin_client()
    reset(client, professor.email)

    for _ in range(6):
        theirs.post(LOGIN, wrong)

    assert lockouts.count() == 2


@pytest.mark.django_db
def test_admin_cannot_reset_their_own_account() -> None:
    client, admin = admin_client()

    response = reset(client, admin.email)

    assert response.status_code == 200
    assert response.context["form"].errors
    assert TOTPDevice.objects.filter(user=admin).exists()
    assert not resets()


@pytest.mark.django_db
def test_admin_can_reset_another_admin() -> None:
    other = AdminFactory()
    give_authenticator(other)
    client, _ = admin_client()

    assert reset(client, other.email).status_code == 302
    assert not TOTPDevice.objects.filter(user=other).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "data",
    [
        {"email": "nobody@polis-demo.example", "confirm": "RESET"},
        {"email": "{email}", "confirm": "yes"},
        {"email": "{email}"},
    ],
)
def test_bad_input_changes_nothing(data: dict[str, str]) -> None:
    professor, _ = locked_professor()
    client, _admin = admin_client()

    response = client.post(RESET, {k: v.format(email=professor.email) for k, v in data.items()})

    assert response.status_code == 200
    assert response.context["form"].errors
    assert TOTPDevice.objects.filter(user=professor).exists()
    assert not resets()


@pytest.mark.django_db
def test_a_get_changes_nothing() -> None:
    professor, _ = locked_professor()
    client, _admin = admin_client()

    client.get(RESET, {"email": professor.email, "confirm": "RESET"})

    assert TOTPDevice.objects.filter(user=professor).exists()
    assert not resets()


@pytest.mark.django_db
def test_only_admins_can_post_and_csrf_is_required() -> None:
    professor, _ = locked_professor()
    other = Client()
    login_with_mfa(other, ProfessorFactory())
    assert reset(other, professor.email).status_code == 403

    strict = Client(enforce_csrf_checks=True)
    login_with_mfa(strict, AdminFactory())
    assert reset(strict, professor.email).status_code == 403

    assert TOTPDevice.objects.filter(user=professor).exists()
    assert not resets()


@pytest.mark.django_db
def test_a_code_checked_while_the_device_is_reset_does_not_crash(rf: RequestFactory) -> None:
    professor = ProfessorFactory()
    device = give_authenticator(professor)
    code = current_code(device)
    stale = TOTPDevice.objects.get(pk=device.pk)
    TOTPDevice.objects.filter(pk=device.pk).delete()
    request = rf.post("/")
    request.user = professor

    assert mfa.verify_code(request, stale, code) is mfa.VerifyResult.WRONG


# --- reset_mfa command ---------------------------------------------------------------------


@pytest.mark.django_db
def test_command_resets_after_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    professor, _ = locked_professor()
    monkeypatch.setattr("builtins.input", lambda prompt="": "yes")

    call_command("reset_mfa", professor.email, stdout=StringIO())

    assert not TOTPDevice.objects.filter(user=professor).exists()
    [row] = resets()
    assert row.actor is None
    assert row.after["via"] == "cli"
    assert row.after["os_user"]


@pytest.mark.django_db
def test_command_does_nothing_without_a_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    professor, _ = locked_professor()
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    with pytest.raises(CommandError):
        call_command("reset_mfa", professor.email, stdout=StringIO())

    assert TOTPDevice.objects.filter(user=professor).exists()
    assert not resets()


@pytest.mark.django_db
def test_command_with_yes_and_unknown_email() -> None:
    admin = AdminFactory()
    give_authenticator(admin)

    call_command("reset_mfa", admin.email, "--yes", stdout=StringIO())

    assert not TOTPDevice.objects.filter(user=admin).exists()
    with pytest.raises(CommandError):
        call_command("reset_mfa", "nobody@polis-demo.example", "--yes", stdout=StringIO())
