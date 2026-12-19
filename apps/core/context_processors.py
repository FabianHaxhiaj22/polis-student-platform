from django.conf import settings
from django.http import HttpRequest


def demo_mode(request: HttpRequest) -> dict[str, bool]:
    """Expose DEMO_MODE so base.html can show the "DEMO, synthetic data" badge."""
    return {"demo_mode": settings.DEMO_MODE}
