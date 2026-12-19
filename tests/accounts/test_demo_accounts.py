import base64
import re
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import RecoveryCode, Role, User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from tests.helpers import give_authenticator

DEMO_PW = "demo-password-for-tests-only-91"  # gitleaks:allow


@pytest.mark.django_db
def test_creates_one_account_per_role_and_audits_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)

    call_command("create_demo_accounts")

    users = {u.email: u for u in User.objects.all()}
    assert {u.role for u in users.values()} == {Role.STUDENT, Role.PROFESSOR, Role.ADMIN}
    assert all(u.email.endswith("@polis-demo.example") for u in users.values())
    assert all(u.check_password(DEMO_PW) for u in users.values())
    entries = AuditLog.objects.filter(action=AuditAction.USER_CREATED)
    assert entries.count() == 3
    assert all(e.after["source"] == "create_demo_accounts" and e.after["os_user"] for e in entries)


@pytest.mark.django_db
def test_rerun_refreshes_instead_of_duplicating(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts")
    student = User.objects.get(email="student@polis-demo.example")
    student.role = Role.ADMIN
    student.save()

    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW + "-new")
    call_command("create_demo_accounts")

    assert User.objects.count() == 3
    student.refresh_from_db()
    assert student.role == Role.STUDENT
    assert student.check_password(DEMO_PW + "-new")
    assert AuditLog.objects.filter(action=AuditAction.USER_UPDATED).count() == 3


@pytest.mark.django_db
def test_refuses_without_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with pytest.raises(CommandError, match="DEMO_PASSWORD"):
        call_command("create_demo_accounts")
    assert not User.objects.exists()


@pytest.mark.django_db
def test_refuses_a_weak_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", "short")
    with pytest.raises(CommandError, match="too weak"):
        call_command("create_demo_accounts")
    assert not User.objects.exists()


@pytest.mark.django_db
@override_settings(DEMO_MODE=False)
def test_refuses_outside_demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    with pytest.raises(CommandError, match="DEMO_MODE"):
        call_command("create_demo_accounts")
    assert not User.objects.exists()


@pytest.mark.django_db
def test_refuses_a_password_similar_to_an_account(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", "professor@polis-demo.example")
    with pytest.raises(CommandError, match="too weak"):
        call_command("create_demo_accounts")
    assert not User.objects.exists()


def test_production_settings_fail_closed_on_demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    from config.settings import production

    try:
        monkeypatch.delenv("DEMO_MODE", raising=False)
        assert importlib.reload(production).DEMO_MODE is False
        monkeypatch.setenv("DEMO_MODE", "True")
        assert importlib.reload(production).DEMO_MODE is True
    finally:
        monkeypatch.delenv("DEMO_MODE", raising=False)
        importlib.reload(production)


@override_settings(DEMO_MODE=True)
def test_deploy_check_warns_while_demo_mode_is_on() -> None:
    from apps.core.checks import check_demo_mode

    assert [m.id for m in check_demo_mode(None)] == ["core.W001"]
    with override_settings(DEMO_MODE=False):
        assert check_demo_mode(None) == []


@pytest.mark.django_db
def test_rerun_audits_only_the_fields_that_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts")
    User.objects.filter(email="admin@polis-demo.example").update(name="Renamed Admin")

    call_command("create_demo_accounts")

    updates = {e.target_id: e for e in AuditLog.objects.filter(action=AuditAction.USER_UPDATED)}
    admin = User.objects.get(email="admin@polis-demo.example")
    student = User.objects.get(email="student@polis-demo.example")
    assert updates[str(admin.pk)].before == {"name": "Renamed Admin"}
    assert updates[str(admin.pk)].after["name"] == "DEMO Admin"
    assert "role" not in updates[str(admin.pk)].after
    assert updates[str(student.pk)].before == {}
    assert updates[str(student.pk)].after["credentials_reset"] is True


@pytest.mark.django_db
def test_rerun_keeps_a_deactivated_account_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts")
    User.objects.filter(email="admin@polis-demo.example").update(is_active=False)

    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW + "-new")
    call_command("create_demo_accounts")

    admin = User.objects.get(email="admin@polis-demo.example")
    assert admin.is_active is False
    assert admin.check_password(DEMO_PW)  # untouched, not even the password
    assert not AuditLog.objects.filter(
        action=AuditAction.USER_UPDATED, target_id=str(admin.pk)
    ).exists()


@pytest.mark.django_db
def test_reactivate_flag_turns_a_deactivated_account_back_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts")
    User.objects.filter(email="admin@polis-demo.example").update(is_active=False)

    call_command("create_demo_accounts", "--reactivate")

    admin = User.objects.get(email="admin@polis-demo.example")
    assert admin.is_active is True
    entry = AuditLog.objects.get(action=AuditAction.USER_UPDATED, target_id=str(admin.pk))
    assert entry.before == {"is_active": False}
    assert entry.after["is_active"] is True


def run_demo(*args: str) -> str:
    out = StringIO()
    call_command("create_demo_accounts", *args, stdout=out)
    return out.getvalue()


def device_of(email: str) -> TOTPDevice:
    return TOTPDevice.objects.get(user__email=email, confirmed=True)


def printed_secret(device: TOTPDevice) -> str:
    return base64.b32encode(device.bin_key).decode().rstrip("=")


@pytest.mark.django_db
def test_professor_and_admin_get_mfa_printed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    monkeypatch.delenv("DEMO_TOTP_SECRET", raising=False)

    first = run_demo()

    for email in ("professor@polis-demo.example", "admin@polis-demo.example"):
        device = device_of(email)
        assert printed_secret(device) in first
        assert User.objects.get(email=email).mfa_enabled
        assert RecoveryCode.objects.filter(user__email=email).count() == 10
    assert not TOTPDevice.objects.filter(user__email="student@polis-demo.example").exists()
    assert len(re.findall(r"\b[A-Z2-9]{5}-[A-Z2-9]{5}\b", first)) == 20
    assert first.count("otpauth://") == 2
    assert AuditLog.objects.filter(action=AuditAction.MFA_ENABLED).count() == 2
    assert not AuditLog.objects.filter(action=AuditAction.MFA_RESET).exists()

    key = device_of("professor@polis-demo.example").key
    second = run_demo()

    assert device_of("professor@polis-demo.example").key == key
    assert "otpauth://" not in second
    assert "--reset-mfa" in second


@pytest.mark.django_db
def test_reset_mfa_flag_replaces_the_authenticator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    monkeypatch.delenv("DEMO_TOTP_SECRET", raising=False)
    run_demo()
    old = device_of("professor@polis-demo.example").key

    output = run_demo("--reset-mfa")

    device = device_of("professor@polis-demo.example")
    assert device.key != old
    assert printed_secret(device) in output
    assert AuditLog.objects.filter(action=AuditAction.MFA_RESET).count() == 2


@pytest.mark.django_db
def test_demo_totp_secret_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # gitleaks:allow
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    monkeypatch.setenv("DEMO_TOTP_SECRET", secret.lower())

    run_demo()

    assert printed_secret(device_of("professor@polis-demo.example")) == secret
    assert printed_secret(device_of("admin@polis-demo.example")) == secret


@pytest.mark.django_db
@pytest.mark.parametrize(
    "secret",
    ["not base32 !!", "JBSWY3DPEHPK3PXP", "JBSWY3DPEHPK3PX\u00eb" * 2, "A" * 72],
)
def test_refuses_a_bad_demo_totp_secret(monkeypatch: pytest.MonkeyPatch, secret: str) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    monkeypatch.setenv("DEMO_TOTP_SECRET", secret)

    with pytest.raises(CommandError, match="DEMO_TOTP_SECRET"):
        run_demo()

    assert not User.objects.exists()


@pytest.mark.django_db
def test_reset_mfa_flag_also_clears_a_students_two_step_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    run_demo()
    student = User.objects.get(email="student@polis-demo.example")
    give_authenticator(student)  # a visitor switched it on with their own phone

    run_demo("--reset-mfa")

    student.refresh_from_db()
    assert not student.mfa_enabled
    assert not TOTPDevice.objects.filter(user=student).exists()
