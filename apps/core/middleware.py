import logging
from collections.abc import Callable
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from .permissions import check_access, get_access_policy

logger = logging.getLogger(__name__)


class DenyByDefaultMiddleware:
    """Enforce the access policy of every resolved view before it runs.

    - No policy: 403, even for admins (a forgotten decorator; the meta-test catches it in CI).
    - A policy: checked here as well as in the view's decorator or mixin, so a class-based view
      whose mixin doesn't run (wrong base order, an overridden dispatch) still can't be reached.

    Static files are served by WhiteNoise before URL resolution, so they never reach this check.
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
    ) -> HttpResponse | None:
        policy = get_access_policy(view_func)
        if policy is None:
            logger.error("View without access policy refused: %s", request.path)
            raise PermissionDenied
        return check_access(request, policy)
