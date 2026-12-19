import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from apps.accounts.models import Role, User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog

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
