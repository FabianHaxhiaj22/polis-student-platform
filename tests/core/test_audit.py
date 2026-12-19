"""AuditLog is insert-only: every edit and delete path must fail."""

import pytest
from django.db import DatabaseError, connection, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory

from apps.accounts.models import User
from apps.core.audit import AuditAction, log_event
from apps.core.models import AuditLog, AuditLogImmutableError


@pytest.fixture
def entry(student: User) -> AuditLog:
    return log_event(AuditAction.LOGIN, actor=student, target=student, after={"note": "x"})


@pytest.mark.django_db
def test_log_event_records_actor_target_and_ip(student: User) -> None:
    request = RequestFactory().get("/", REMOTE_ADDR="192.0.2.44")
    entry = log_event(
        AuditAction.LOGIN,
        actor=student,
        target=student,
        before={"a": 1},
        after={"a": 2},
        request=request,
    )
    entry.refresh_from_db()
    assert entry.action == "auth.login"
    assert entry.actor == student
    assert (entry.target_type, entry.target_id) == ("accounts.user", str(student.pk))
    assert (entry.before, entry.after) == ({"a": 1}, {"a": 2})
    assert entry.ip == "192.0.2.44"
    assert entry.created_at is not None


@pytest.mark.django_db
def test_anonymous_actor_is_stored_as_none() -> None:
    from django.contrib.auth.models import AnonymousUser

    assert log_event(AuditAction.LOGIN_FAILED, actor=AnonymousUser()).actor is None


@pytest.mark.django_db
def test_save_on_existing_row_is_refused(entry: AuditLog) -> None:
    entry.action = "tampered"
    with pytest.raises(AuditLogImmutableError):
        entry.save()


@pytest.mark.django_db
def test_instance_delete_is_refused(entry: AuditLog) -> None:
    with pytest.raises(AuditLogImmutableError):
        entry.delete()


@pytest.mark.django_db
def test_queryset_update_and_delete_are_refused(entry: AuditLog) -> None:
    with pytest.raises(AuditLogImmutableError):
        AuditLog.objects.filter(pk=entry.pk).update(action="tampered")
    with pytest.raises(AuditLogImmutableError):
        AuditLog.objects.all().delete()
    with pytest.raises(AuditLogImmutableError):
        entry.action = "tampered"
        AuditLog.objects.bulk_update([entry], ["action"])


@pytest.mark.django_db
@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE core_auditlog SET action = 'tampered' WHERE id = %s",
        "DELETE FROM core_auditlog WHERE id = %s",
    ],
)
def test_database_trigger_refuses_raw_sql_changes(entry: AuditLog, sql: str) -> None:
    with (
        pytest.raises(DatabaseError, match="insert-only"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(sql, [entry.pk])
    entry.refresh_from_db()
    assert entry.action == "auth.login"


@pytest.mark.django_db
def test_users_with_audit_entries_cannot_be_deleted(entry: AuditLog, student: User) -> None:
    with pytest.raises(ProtectedError):
        student.delete()
