from typing import Any

from django.conf import settings
from django.core.checks import CheckMessage, Tags, Warning, register


@register(Tags.security, deploy=True)
def check_demo_mode(app_configs: Any, **kwargs: Any) -> list[CheckMessage]:
    """Warn on `check --deploy` when demo mode is on (DEMO badge, demo accounts allowed)."""
    if not settings.DEMO_MODE:
        return []
    return [
        Warning(
            "DEMO_MODE is on: pages show the DEMO badge and create_demo_accounts can create "
            "logins with a shared password.",
            hint="Set DEMO_MODE=False for any install that holds real data.",
            id="core.W001",
        )
    ]
