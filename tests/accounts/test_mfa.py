"""MFA setup, the code step, wrong and reused codes, throttling and the lock."""

import base64
from collections.abc import Callable
from datetime import timedelta

import pytest
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import mfa
from apps.accounts.models import Role, User
from apps.core.audit import AuditAction
from apps.core.models import AuditLog
from tests.factories import ProfessorFactory, StudentFactory
from tests.helpers import current_code, give_authenticator

SETUP = reverse("accounts:mfa_setup")
VERIFY = reverse("accounts:mfa_verify")
PROFESSOR_HOME = reverse("core:professor_dashboard")


def audit_count(action: AuditAction, user: User) -> int:
    return AuditLog.objects.filter(action=action, target_id=str(user.pk)).count()


def wrong_code(device: TOTPDevice) -> str:
    return "000000" if current_code(device) != "000000" else "111111"


# --- Setup ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_setup_shows_a_qr_code_and_the_secret(client: Client) -> None:
    professor = ProfessorFactory()
    client.force_login(professor)

    response = client.get(SETUP)

    assert response.status_code == 200
    assert 'src="data:image/svg+xml;base64,' in response.content.decode()
    assert response.context["secret"].replace(" ", "")
    assert response["Cache-Control"].startswith("max-age=0")  # never_cache: secret not cached


@pytest.mark.django_db
def test_setup_keeps_the_same_secret_across_reloads(client: Client) -> None:
    client.force_login(ProfessorFactory())
    assert client.get(SETUP).context["secret"] == client.get(SETUP).context["secret"]


@pytest.mark.django_db
def test_wrong_setup_code_does_not_turn_mfa_on(client: Client) -> None:
    professor = ProfessorFactory()
    client.force_login(professor)
    client.get(SETUP)
    device = TOTPDevice.objects.get(user=professor)

    response = client.post(SETUP, {"code": wrong_code(device)})

    assert response.status_code == 200
    device.refresh_from_db()
    professor.refresh_from_db()
    assert not device.confirmed
    assert not professor.mfa_enabled
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
def test_right_setup_code_turns_mfa_on_and_verifies_the_session(client: Client) -> None:
    professor = ProfessorFactory()
    client.force_login(professor)
    client.get(SETUP)
    device = TOTPDevice.objects.get(user=professor)
    key_before = client.session.session_key

    response = client.post(f"{SETUP}?next={PROFESSOR_HOME}", {"code": current_code(device)})

    assert response.status_code == 200  # the recovery codes, shown once
    assert response.context["next"] == PROFESSOR_HOME
    device.refresh_from_db()
    professor.refresh_from_db()
    assert device.confirmed and professor.mfa_enabled
    assert client.session.session_key != key_before
    assert client.get(PROFESSOR_HOME).status_code == 200
    assert audit_count(AuditAction.MFA_ENABLED, professor) == 1


@pytest.mark.django_db
def test_a_setup_secret_seen_in_one_session_cannot_be_confirmed_from_another() -> None:
    """Someone with only the password opens setup and copies the secret; the real user then
    sets up in their own session. The copied secret must be worthless."""
    professor = ProfessorFactory()
    attacker, real_user = Client(), Client()
    attacker.force_login(professor)
    attacker.get(SETUP)
    copied = TOTPDevice.objects.get(user=professor)
    copied_code = current_code(copied)  # what the attacker's app would show

    real_user.force_login(professor)
    real_secret = real_user.get(SETUP).context["secret"]

    assert real_secret.replace(" ", "") != base64.b32encode(copied.bin_key).decode().rstrip("=")
    assert not TOTPDevice.objects.filter(pk=copied.pk).exists()  # copied secret is gone
    real_user.get(SETUP)
    response = real_user.post(SETUP, {"code": copied_code})
    assert response.status_code == 200  # refused: not this session's secret
    assert not TOTPDevice.objects.filter(user=professor, confirmed=True).exists()


@pytest.mark.django_db
def test_two_sessions_never_see_the_same_setup_secret() -> None:
    professor = ProfessorFactory()
    first, second = Client(), Client()
    first.force_login(professor)
    second.force_login(professor)

    secret_one = first.get(SETUP).context["secret"]
    secret_two = second.get(SETUP).context["secret"]

    assert secret_one != secret_two
    assert TOTPDevice.objects.filter(user=professor, confirmed=False).count() == 1


@pytest.mark.django_db
def test_password_alone_cannot_replace_an_existing_authenticator(client: Client) -> None:
    """Someone with only the password must not get a fresh secret from the setup page."""
    professor = ProfessorFactory()
    device = give_authenticator(professor)
    client.force_login(professor)

    response = client.get(SETUP)
    assert response.status_code == 302
    assert response["Location"].startswith(VERIFY)

    response = client.post(SETUP, {"code": "123456"})
    assert response.status_code == 302
    assert list(TOTPDevice.objects.filter(user=professor)) == [device]


@pytest.mark.django_db
def test_student_may_turn_mfa_on_and_is_then_held_to_it(client: Client) -> None:
    student = StudentFactory()
    client.force_login(student)
    assert client.get(reverse("core:student_dashboard")).status_code == 200  # optional

    client.get(SETUP)
    device = TOTPDevice.objects.get(user=student)
    client.post(SETUP, {"code": current_code(device)})
    client.logout()

    client.force_login(student)
    response = client.get(reverse("core:student_dashboard"))
    assert response.status_code == 302
    assert response["Location"].startswith(VERIFY)


# --- The code step -------------------------------------------------------------------------


@pytest.fixture
def pending(client: Client) -> tuple[Client, User, TOTPDevice]:
    """A professor past the password step, with MFA set up, who hasn't entered a code yet."""
    professor = ProfessorFactory()
    device = give_authenticator(professor)
    client.force_login(professor)
    return client, professor, device


@pytest.mark.django_db
def test_right_code_verifies_rotates_the_session_and_is_audited(
    pending: tuple[Client, User, TOTPDevice],
) -> None:
    client, professor, device = pending
    key_before = client.session.session_key

    response = client.post(f"{VERIFY}?next={PROFESSOR_HOME}", {"code": current_code(device)})

    assert response["Location"] == PROFESSOR_HOME
    assert client.session[DEVICE_ID_SESSION_KEY] == device.persistent_id
    assert client.session.session_key != key_before
    assert client.get(PROFESSOR_HOME).status_code == 200
    assert audit_count(AuditAction.MFA_VERIFIED, professor) == 1


@pytest.mark.django_db
def test_next_pointing_off_site_is_ignored(pending: tuple[Client, User, TOTPDevice]) -> None:
    client, _, device = pending
    response = client.post(f"{VERIFY}?next=https://evil.example/", {"code": current_code(device)})
    assert response["Location"] == reverse("core:home")


@pytest.mark.django_db
def test_wrong_code_fails_and_is_audited(pending: tuple[Client, User, TOTPDevice]) -> None:
    client, professor, device = pending

    response = client.post(VERIFY, {"code": wrong_code(device)})

    assert response.status_code == 200
    assert DEVICE_ID_SESSION_KEY not in client.session
    assert client.get(PROFESSOR_HOME).status_code == 302
    entry = AuditLog.objects.get(action=AuditAction.MFA_FAILED, target_id=str(professor.pk))
    assert entry.after == {"failures": 1}
    assert "000000" not in str(entry.after) and "111111" not in str(entry.after)


@pytest.mark.django_db
@pytest.mark.parametrize("code", ["", "abcdef", "12345678901234567"])
def test_malformed_codes_fail(pending: tuple[Client, User, TOTPDevice], code: str) -> None:
    client, _, _ = pending
    response = client.post(VERIFY, {"code": code})
    assert response.status_code == 200
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
def test_a_used_code_cannot_be_used_again(pending: tuple[Client, User, TOTPDevice]) -> None:
    client, professor, device = pending
    code = current_code(device)
    client.post(VERIFY, {"code": code})
    client.logout()

    client.force_login(professor)
    response = client.post(VERIFY, {"code": code})

    assert response.status_code == 200
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
def test_an_old_code_fails(pending: tuple[Client, User, TOTPDevice]) -> None:
    client, _, device = pending
    old = TOTP(device.bin_key, device.step, device.t0, device.digits)
    old.time = timezone.now().timestamp() - 10 * 60  # 10 minutes ago

    response = client.post(VERIFY, {"code": f"{old.token():06d}"})

    assert response.status_code == 200
    assert client.get(PROFESSOR_HOME).status_code == 302


@pytest.mark.django_db
@override_settings(OTP_TOTP_THROTTLE_FACTOR=1)
def test_django_otp_makes_you_wait_after_a_wrong_code(
    pending: tuple[Client, User, TOTPDevice],
) -> None:
    client, _, device = pending
    client.post(VERIFY, {"code": wrong_code(device)})

    response = client.post(VERIFY, {"code": current_code(device)})  # right, but too soon

    assert "Wait a few seconds" in response.content.decode()
    assert client.get(PROFESSOR_HOME).status_code == 302


# --- The lock ------------------------------------------------------------------------------


@pytest.fixture
def move_clock(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Move the clock the MFA lock reads (TOTP codes keep using the real time)."""

    def move(minutes: int) -> None:
        later = timezone.now() + timedelta(minutes=minutes)
        monkeypatch.setattr(mfa, "_now", lambda: later)

    return move


def fail_until_locked(client: Client, device: TOTPDevice) -> None:
    for _ in range(4):
        assert client.post(VERIFY, {"code": wrong_code(device)}).status_code == 200
    response = client.post(VERIFY, {"code": wrong_code(device)})
    assert response.status_code == 429


@pytest.mark.django_db
def test_five_wrong_codes_end_the_session_and_lock_mfa(
    pending: tuple[Client, User, TOTPDevice],
) -> None:
    client, professor, device = pending

    fail_until_locked(client, device)

    assert "_auth_user_id" not in client.session  # logged out
    assert audit_count(AuditAction.MFA_FAILED, professor) == 5
    assert audit_count(AuditAction.MFA_LOCKED, professor) == 1


@pytest.mark.django_db
def test_logging_in_again_during_the_lock_does_not_help(
    pending: tuple[Client, User, TOTPDevice],
) -> None:
    client, professor, device = pending
    fail_until_locked(client, device)

    client.force_login(professor)
    assert client.get(VERIFY).status_code == 429
    client.force_login(professor)
    response = client.post(VERIFY, {"code": current_code(device)})  # even the right code

    assert response.status_code == 429
    assert "_auth_user_id" not in client.session
    assert audit_count(AuditAction.MFA_LOCKED, professor) == 1  # one row per lock


@pytest.mark.django_db
def test_the_lock_ends_after_15_minutes(
    pending: tuple[Client, User, TOTPDevice], move_clock: Callable[..., None]
) -> None:
    client, professor, device = pending
    fail_until_locked(client, device)
    move_clock(minutes=16)

    client.force_login(professor)
    response = client.post(VERIFY, {"code": current_code(device)})

    assert response.status_code == 302
    assert client.get(PROFESSOR_HOME).status_code == 200
    device.refresh_from_db()
    assert device.throttling_failure_count == 0


@pytest.mark.django_db
def test_after_the_lock_one_typo_does_not_lock_again(
    pending: tuple[Client, User, TOTPDevice], move_clock: Callable[..., None]
) -> None:
    client, professor, device = pending
    fail_until_locked(client, device)
    move_clock(minutes=16)

    client.force_login(professor)
    assert client.post(VERIFY, {"code": wrong_code(device)}).status_code == 200  # just wrong
    response = client.post(VERIFY, {"code": current_code(device)})

    assert response.status_code == 302
    assert audit_count(AuditAction.MFA_LOCKED, professor) == 1


@pytest.mark.django_db
def test_each_further_lock_lasts_twice_as_long(
    pending: tuple[Client, User, TOTPDevice], move_clock: Callable[..., None]
) -> None:
    client, professor, device = pending
    fail_until_locked(client, device)  # lock 1: 15 minutes
    move_clock(minutes=16)
    client.force_login(professor)
    fail_until_locked(client, device)  # lock 2: 30 minutes (its row has the real time)

    move_clock(minutes=20)
    client.force_login(professor)
    assert client.post(VERIFY, {"code": current_code(device)}).status_code == 429  # still on

    move_clock(minutes=31)
    client.force_login(professor)
    assert client.post(VERIFY, {"code": current_code(device)}).status_code == 302
    assert audit_count(AuditAction.MFA_LOCKED, professor) == 2


def record_locks(user: User, count: int) -> list[AuditLog]:
    return [
        AuditLog.objects.create(
            action=str(AuditAction.MFA_LOCKED), target_type="accounts.user", target_id=str(user.pk)
        )
        for _ in range(count)
    ]


@pytest.mark.django_db
def test_lock_length_is_capped_at_24_hours(pending: tuple[Client, User, TOTPDevice]) -> None:
    _, professor, device = pending
    newest = record_locks(professor, 10)[-1]  # 15 min x 2^9 would be more than 5 days

    assert mfa.locked_until(device) == newest.created_at + timedelta(hours=24)


@pytest.mark.django_db
def test_a_running_lock_does_not_shrink_as_older_locks_age_out(
    pending: tuple[Client, User, TOTPDevice],
    move_clock: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Seven locks, each taken as the previous one ended (0:00, 0:15, 0:45, 1:45, 3:45, 7:45,
    15:45). The 7th lasts 15 min x 2^6 = 16 hours from when it started, even after the first
    locks are more than 24 hours old."""
    _, professor, device = pending
    start = timezone.now() - timedelta(minutes=945)
    real_now = timezone.now
    for minutes in (0, 15, 45, 105, 225, 465, 945):
        monkeypatch.setattr(timezone, "now", lambda m=minutes: start + timedelta(minutes=m))
        newest = record_locks(professor, 1)[0]
    monkeypatch.setattr(timezone, "now", real_now)
    expected_end = newest.created_at + timedelta(hours=16)

    move_clock(minutes=15 * 60)  # 15 hours after the 7th lock; the 1st is now 30 hours old
    assert mfa.locked_until(device) == expected_end
    move_clock(minutes=16 * 60 + 1)
    assert mfa.locked_until(device) is None


@pytest.mark.django_db
@override_settings(MFA_LOCK_MAX=timedelta(days=3))
def test_a_longer_lock_max_is_honoured(
    pending: tuple[Client, User, TOTPDevice], move_clock: Callable[..., None]
) -> None:
    _, professor, device = pending
    newest = record_locks(professor, 12)[-1]

    move_clock(minutes=48 * 60)  # two days later, well past the default 24-hour window
    assert mfa.locked_until(device) == newest.created_at + timedelta(days=3)


@pytest.mark.django_db
def test_a_right_code_resets_the_count(pending: tuple[Client, User, TOTPDevice]) -> None:
    client, professor, device = pending
    for _ in range(4):
        client.post(VERIFY, {"code": wrong_code(device)})
    client.post(VERIFY, {"code": current_code(device)})
    client.logout()

    client.force_login(professor)
    assert client.post(VERIFY, {"code": wrong_code(device)}).status_code == 200  # not locked


# --- Who must use MFA ----------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.ADMIN])
def test_staff_without_mfa_are_sent_to_setup_from_verify(client: Client, role: Role) -> None:
    client.force_login(StudentFactory(role=role))
    response = client.get(VERIFY)
    assert response["Location"].startswith(SETUP)


@pytest.mark.django_db
def test_overview_offers_setup_to_a_student_without_mfa(client: Client) -> None:
    client.force_login(StudentFactory())
    response = client.get(reverse("accounts:mfa"))
    assert response.status_code == 200
    assert SETUP in response.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("right", [True, False])
def test_codes_are_checked_with_the_device_row_locked(
    pending: tuple[Client, User, TOTPDevice], right: bool
) -> None:
    """Parallel requests must queue on the device row, or they could all pass the throttle and
    lock checks at once, or use one code twice."""
    client, _, device = pending
    code = current_code(device) if right else wrong_code(device)

    with CaptureQueriesContext(connection) as queries:
        client.post(VERIFY, {"code": code})

    locking = [
        q["sql"] for q in queries if "otp_totp_totpdevice" in q["sql"] and "FOR UPDATE" in q["sql"]
    ]
    assert locking, "the TOTP device must be read with SELECT ... FOR UPDATE"


@pytest.mark.django_db
def test_setup_confirms_with_the_device_row_locked(client: Client) -> None:
    client.force_login(ProfessorFactory())
    client.get(SETUP)
    device = TOTPDevice.objects.get(confirmed=False)

    with CaptureQueriesContext(connection) as queries:
        client.post(SETUP, {"code": current_code(device)})

    assert any("FOR UPDATE" in q["sql"] for q in queries)
