"""Test helpers for MFA: give a user a confirmed authenticator and sign in past the MFA step."""

from django.test import Client
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts.models import User


def give_authenticator(user: User) -> TOTPDevice:
    """A confirmed TOTP device, as after a finished MFA setup."""
    user.mfa_enabled = True
    user.save(update_fields=["mfa_enabled"])
    return TOTPDevice.objects.create(user=user, name="authenticator", confirmed=True)


def current_code(device: TOTPDevice) -> str:
    """The code the user's authenticator app would show right now."""
    totp = TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    return f"{totp.token():0{device.digits}d}"


def login_with_mfa(client: Client, user: User) -> TOTPDevice:
    """Sign in and mark the session MFA-verified (what the code page does after a right code)."""
    device = TOTPDevice.objects.filter(user=user, confirmed=True).first() or give_authenticator(
        user
    )
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return device
