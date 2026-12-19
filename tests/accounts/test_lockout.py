from datetime import timedelta

import pytest
from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from tests.factories import TEST_PASSWORD

LOGIN = reverse("accounts:login")


def attempt(client: Client, email: str, password: str, ip: str = "198.51.100.10"):
    return client.post(LOGIN, {"username": email, "password": password}, REMOTE_ADDR=ip)


def test_lockout_settings_match_security_doc() -> None:
    assert settings.AXES_FAILURE_LIMIT == 5
    assert timedelta(minutes=15) == settings.AXES_COOLOFF_TIME
    assert settings.AXES_LOCKOUT_PARAMETERS == [["username", "ip_address"]]
    assert settings.AXES_CLIENT_IP_CALLABLE == "apps.core.client_ip.client_ip"


@pytest.mark.django_db
def test_five_failures_lock_out_even_the_correct_password(client: Client, student: User) -> None:
    for _ in range(4):
        assert attempt(client, student.email, "wrong").status_code == 200

    fifth = attempt(client, student.email, "wrong")
    assert fifth.status_code == 429

    locked = attempt(client, student.email, TEST_PASSWORD)
    assert locked.status_code == 429
    assert b"Too many attempts" in locked.content
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_lockout_counts_email_case_insensitively(client: Client, student: User) -> None:
    for variant in [student.email, student.email.upper()] * 3:
        response = attempt(client, variant, "wrong")
    assert response.status_code == 429


@pytest.mark.django_db
def test_lockout_is_per_email_and_ip_pair(client: Client, student: User) -> None:
    for _ in range(5):
        attempt(client, student.email, "wrong", ip="198.51.100.10")

    from_other_ip = attempt(client, student.email, TEST_PASSWORD, ip="198.51.100.99")

    assert from_other_ip.status_code == 302


@pytest.mark.django_db
def test_lockout_page_does_not_reveal_whether_the_account_exists(client: Client) -> None:
    for _ in range(5):
        response = attempt(client, "nobody@polis-test.example", "wrong")
    assert response.status_code == 429
    assert b"nobody@polis-test.example" not in response.content


@pytest.mark.django_db
def test_lockout_is_audited_once_per_lockout(client: Client, student: User) -> None:
    for _ in range(9):  # 5 to lock, then 4 refused attempts during the lockout
        attempt(client, student.email, "wrong")

    entry = AuditLog.objects.get(action=AuditAction.LOCKOUT)
    assert entry.target_id == str(student.pk)
    assert entry.ip == "198.51.100.10"


@pytest.mark.django_db
@override_settings(TRUSTED_PROXY_COUNT=1)
def test_behind_one_proxy_lockout_uses_the_real_client_ip(client: Client, student: User) -> None:
    """Regression: with ipware's strict mode, one proxy gave every client the IP None."""
    for _ in range(5):
        client.post(
            LOGIN,
            {"username": student.email, "password": "wrong"},
            REMOTE_ADDR="10.0.0.2",
            HTTP_X_FORWARDED_FOR="203.0.113.5",
        )

    other_client = client.post(
        LOGIN,
        {"username": student.email, "password": TEST_PASSWORD},
        REMOTE_ADDR="10.0.0.2",
        HTTP_X_FORWARDED_FOR="203.0.113.99",
    )

    assert other_client.status_code == 302  # a different real client isn't locked out
    assert AuditLog.objects.get(action=AuditAction.LOCKOUT).ip == "203.0.113.5"


@pytest.mark.django_db
def test_success_resets_the_failure_count(client: Client, student: User) -> None:
    for _ in range(4):
        attempt(client, student.email, "wrong")
    assert attempt(client, student.email, TEST_PASSWORD).status_code == 302
    client.post(reverse("accounts:logout"))

    for _ in range(4):
        response = attempt(client, student.email, "wrong")
    assert response.status_code == 200
