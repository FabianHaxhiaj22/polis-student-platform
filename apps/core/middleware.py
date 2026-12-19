import logging
from collections.abc import Callable
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from .permissions import get_access_policy

logger = logging.getLogger(__name__)


class DenyByDefaultMiddleware:
    """Refuse (403) any resolved view that has no access policy from apps.core.permissions.

    A safety net for a forgotten decorator; the access-matrix meta-test catches the same
    mistake in CI. Static files are served by WhiteNoise before URL resolution, so they
    never reach this check.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_view(
        self,
        request: HttpRequest,
        view_func: Callable[..., Any],
        view_args: tuple[Any, ...],
        view_kwargs: dict[str, Any],
    ) -> None:
        if get_access_policy(view_func) is None:
            logger.error("View without access policy refused: %s", request.path)
            raise PermissionDenied
