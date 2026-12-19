"""Recovery codes: made at setup, shown once, stored hashed, one use each, regenerated."""

import pytest
from django.test import Client
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import RecoveryCode, User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from tests.factories import ProfessorFactory
from tests.helpers import current_code, give_authenticator, login_with_mfa

SETUP = reverse("accounts:mfa_setup")
VERIFY = reverse("accounts:mfa_verify")
REGENERATE = reverse("accounts:mfa_recovery_codes")
PROFESSOR_HOME = reverse("core:professor_dashboard")


def finish_setup(client: Client, user: User) -> list[str]:
    client.force_login(user)
    client.get(SETUP)
    device = TOTPDevice.objects.get(user=user)
    response = client.post(SETUP, {"code": current_code(device)})
    assert response.status_code == 200
    return list(response.context["codes"])


def wrong_code(device: TOTPDevice) -> str:
    return "000000" if current_code(device) != "000000" else "111111"


@pytest.mark.django_db
def test_setup_shows_ten_different_codes_once_and_never_caches_them(client: Client) -> None:
    professor = ProfessorFactory()
    client.force_login(professor)
    client.get(SETUP)
    device = TOTPDevice.objects.get(user=professor)

    response = client.post(SETUP, {"code": current_code(device)})

    codes = response.context["codes"]
    assert len(codes) == len(set(codes)) == 10
    assert all(len(code) == 11 and code[5] == "-" for code in codes)
    assert "no-store" in response["Cache-Control"]
    assert codes[0] in response.content.decode()
    assert codes[0] not in client.get(reverse("accounts:mfa")).content.decode()  # never again


@pytest.mark.django_db
def test_codes_are_stored_only_as_hashes(client: Client) -> None:
    professor = ProfessorFactory()
    codes = finish_setup(client, professor)

    stored = list(RecoveryCode.objects.filter(user=professor).values_list("code_hash", flat=True))
    assert len(stored) == 10
    for code in codes:
        assert code not in stored and code.replace("-", "") not in stored
    entry = AuditLog.objects.get(action=AuditAction.RECOVERY_CODES_CREATED)
    assert entry.after == {"reason": "setup", "count": 10}
    assert not any(code in str(entry.after) for code in codes)


@pytest.mark.django_db
def test_a_recovery_code_logs_in_once(client: Client) -> None:
    professor = ProfessorFactory()
    codes = finish_setup(client, professor)
    client.logout()

    client.force_login(professor)
    response = client.post(VERIFY, {"code": codes[0].lower().replace("-", " ")})  # typed loosely
    assert response.status_code == 302
    assert client.get(PROFESSOR_HOME).status_code == 200
    entry = AuditLog.objects.get(action=AuditAction.RECOVERY_CODE_USED)
    assert entry.after == {"remaining": 9}
    client.logout()

    client.force_login(professor)
    response = client.post(VERIFY, {"code": codes[0]})
    assert response.status_code == 200
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
def test_another_users_recovery_code_does_not_work(client: Client) -> None:
    other_codes = finish_setup(client, ProfessorFactory())
    client.logout()
    professor = ProfessorFactory()
    give_authenticator(professor)

    client.force_login(professor)
    response = client.post(VERIFY, {"code": other_codes[0]})

    assert response.status_code == 200
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
def test_wrong_recovery_codes_count_towards_the_lock(client: Client) -> None:
    professor = ProfessorFactory()
    device = give_authenticator(professor)
    client.force_login(professor)

    for _ in range(4):
        assert client.post(VERIFY, {"code": "AAAAA-AAAAA"}).status_code == 200
    assert client.post(VERIFY, {"code": "AAAAA-AAAAA"}).status_code == 429

    client.force_login(professor)
    assert client.post(VERIFY, {"code": current_code(device)}).status_code == 429


@pytest.mark.django_db
def test_regenerating_needs_an_app_code_and_replaces_the_old_codes(client: Client) -> None:
    professor = ProfessorFactory()
    old_codes = finish_setup(client, professor)
    device = TOTPDevice.objects.get(user=professor)

    assert client.post(REGENERATE, {"code": old_codes[0]}).status_code == 200  # not accepted
    assert "codes" not in (client.post(REGENERATE, {"code": wrong_code(device)}).context or {})
    assert RecoveryCode.objects.filter(user=professor, used_at__isnull=True).count() == 10

    device.refresh_from_db()
    device.last_t = -1  # the setup code was used a moment ago; allow a fresh one in this test
    device.save(update_fields=["last_t"])
    response = client.post(REGENERATE, {"code": current_code(device)})

    new_codes = response.context["codes"]
    assert set(new_codes).isdisjoint(old_codes)
    client.logout()
    client.force_login(professor)
    assert client.post(VERIFY, {"code": old_codes[1]}).status_code == 200  # old code dead
    assert client.post(VERIFY, {"code": new_codes[0]}).status_code == 302
    assert AuditLog.objects.filter(
        action=AuditAction.RECOVERY_CODES_CREATED, after__reason="regenerated"
    ).exists()


@pytest.mark.django_db
def test_overview_shows_how_many_codes_are_left(client: Client) -> None:
    professor = ProfessorFactory()
    login_with_mfa(client, professor)
    response = client.get(reverse("accounts:mfa"))
    assert response.context["remaining_codes"] == 0
