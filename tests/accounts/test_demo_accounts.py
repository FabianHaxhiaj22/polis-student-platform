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
    assert AuditLog.objects.filter(action=AuditAction.USER_CREATED).count() == 3


@pytest.mark.django_db
def test_rerun_refreshes_instead_of_duplicating(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW)
    call_command("create_demo_accounts")
    student = User.objects.get(email="student@polis-demo.example")
    student.role, student.is_active = Role.ADMIN, False
    student.save()

    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PW + "-new")
    call_command("create_demo_accounts")

    assert User.objects.count() == 3
    student.refresh_from_db()
    assert (student.role, student.is_active) == (Role.STUDENT, True)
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
