import re

import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from tests.factories import TEST_PASSWORD, StudentFactory

RESET = reverse("accounts:password_reset")
DONE = reverse("accounts:password_reset_done")
NEW_PASSWORD = "a-brand-new-long-passphrase-77"  # test-only


def reset_link(body: str) -> str:
    match = re.search(r"https?://[^/\s]+(/accounts/password-reset/[^\s]+/)", body)
    assert match, body
    return match.group(1)


@pytest.mark.django_db
def test_known_and_unknown_emails_get_the_same_response(client: Client, student: User) -> None:
    known = client.post(RESET, {"email": student.email})
    unknown = client.post(RESET, {"email": "nobody@polis-test.example"})

    assert known.status_code == unknown.status_code == 302
    assert known["Location"] == unknown["Location"] == DONE
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [student.email]


@pytest.mark.django_db
def test_inactive_accounts_get_no_email(client: Client) -> None:
    user = StudentFactory(is_active=False)
    client.post(RESET, {"email": user.email})
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_reset_flow_changes_password_is_single_use_and_is_audited(
    client: Client, student: User
) -> None:
    client.post(RESET, {"email": student.email})
    link = reset_link(mail.outbox[0].body)

    # Django swaps the token for a session marker and redirects to the "set-password" URL.
    form_page = client.get(link, follow=True)
    assert form_page.context["validlink"] is True
    set_url = form_page.redirect_chain[-1][0]
    done = client.post(set_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
    assert done.status_code == 302
    assert done["Location"] == reverse("accounts:password_reset_complete")

    student.refresh_from_db()
    assert student.check_password(NEW_PASSWORD)
    assert not student.check_password(TEST_PASSWORD)

    reused = Client().get(link, follow=True)
    assert reused.context["validlink"] is False

    requested = AuditLog.objects.get(action=AuditAction.RESET_REQUESTED)
    assert requested.target_id == str(student.pk)
    completed = AuditLog.objects.get(action=AuditAction.RESET_COMPLETED)
    assert completed.actor == student


@pytest.mark.django_db
def test_reset_request_for_unknown_email_is_audited_without_target(client: Client) -> None:
    client.post(RESET, {"email": "nobody@polis-test.example"})
    entry = AuditLog.objects.get(action=AuditAction.RESET_REQUESTED)
    assert entry.target_id == ""
    assert entry.after is None


@pytest.mark.django_db
def test_reset_rejects_a_short_password(client: Client, student: User) -> None:
    client.post(RESET, {"email": student.email})
    form_page = client.get(reset_link(mail.outbox[0].body), follow=True)
    set_url = form_page.redirect_chain[-1][0]

    response = client.post(set_url, {"new_password1": "short-pw", "new_password2": "short-pw"})

    assert response.status_code == 200
    assert not AuditLog.objects.filter(action=AuditAction.RESET_COMPLETED).exists()
