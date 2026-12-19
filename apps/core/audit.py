"""The one way to write the audit log.

Never pass passwords, TOTP or recovery codes, session ids, reset tokens or full grade
records in `before`/`after`. Pass only the fields that changed.
"""

import logging
from enum import StrEnum
from typing import Any

from django.db import models
from django.http import HttpRequest

from .client_ip import client_ip as resolve_client_ip
from .models import AuditLog

logger = logging.getLogger(__name__)


class AuditAction(StrEnum):
    LOGIN = "auth.login"
    LOGOUT = "auth.logout"
    LOGIN_FAILED = "auth.login_failed"
    LOCKOUT = "auth.lockout"
    RESET_REQUESTED = "auth.password_reset_requested"
    RESET_COMPLETED = "auth.password_reset_completed"
    USER_CREATED = "accounts.user_created"
    USER_UPDATED = "accounts.user_updated"
    MFA_ENABLED = "mfa.enabled"
    MFA_VERIFIED = "mfa.verified"
    MFA_FAILED = "mfa.failed"
    MFA_LOCKED = "mfa.locked"
    RECOVERY_CODES_CREATED = "mfa.recovery_codes_created"
    RECOVERY_CODE_USED = "mfa.recovery_code_used"
    MFA_RESET = "mfa.reset"
    MATERIAL_UPLOADED = "courses.material_uploaded"
    MATERIAL_DELETED = "courses.material_deleted"
    GRADE_CREATED = "grades.grade_created"
    GRADE_UPDATED = "grades.grade_updated"


def client_ip(request: HttpRequest | None) -> str | None:
    """Client IP, resolved the same way as for lockouts (apps/core/client_ip.py)."""
    if request is None:
        return None
    return resolve_client_ip(request)


def log_event(
    action: AuditAction,
    *,
    actor: Any = None,
    target: models.Model | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request: HttpRequest | None = None,
) -> AuditLog:
    """Insert one audit entry. `actor` is a User or None (anonymous / unknown)."""
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    entry = AuditLog.objects.create(
        actor=actor,
        action=str(action),
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        before=before,
        after=after,
        ip=client_ip(request),
    )
    logger.info(
        "audit %s actor=%s target=%s:%s",
        action,
        getattr(actor, "pk", None),
        entry.target_type,
        entry.target_id,
    )
    return entry
