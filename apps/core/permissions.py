"""The one place that decides who may reach a view.

Every view carries exactly one access policy:

- `@public_view`: anyone, including anonymous users. Only for pages with no user data.
- `@login_required_view`: any signed-in user, whatever the role.
- `@role_required(Role.X, ...)` or `RoleRequiredMixin` with `allowed_roles`: signed-in users
  with one of the listed roles.
- `@mfa_pending_view`: signed-in users who may still owe their MFA step. Only for the MFA
  setup and code pages themselves.

Anonymous users are redirected to login (302). A signed-in user who must use MFA (professors,
admins, students who switched it on) and hasn't entered a code in this session is redirected
to MFA setup or the code page (302) from every view except public and `mfa_pending_view` ones.
Signed-in users with the wrong role get 403.
`DenyByDefaultMiddleware` checks every policy again before the view runs (so a decorator or
mixin that somehow doesn't run can't open a view) and refuses any view without a policy; the
access-matrix meta-test fails for it too. Never write `if user.role == ...` checks in views.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import wraps
from typing import Any, ClassVar

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.views import View

from apps.accounts.mfa import mfa_redirect
from apps.accounts.models import Role

ACCESS_ATTR = "access_policy"


@dataclass(frozen=True)
class AccessPolicy:
    kind: str  # "public", "authenticated" or "roles"
    roles: frozenset[str] = frozenset()
    mfa_exempt: bool = False  # only the MFA setup and code pages


PUBLIC = AccessPolicy("public")
AUTHENTICATED = AccessPolicy("authenticated")
MFA_PENDING = AccessPolicy("authenticated", mfa_exempt=True)


def get_access_policy(view: Callable[..., Any]) -> AccessPolicy | None:
    """The policy on a view function, or on the class behind a class-based view."""
    policy = getattr(view, ACCESS_ATTR, None)
    if policy is None and hasattr(view, "view_class"):
        policy = getattr(view.view_class, ACCESS_ATTR, None)
    return policy


def check_access(request: HttpRequest, policy: AccessPolicy) -> HttpResponse | None:
    """Return a redirect to login for anonymous users, a redirect to the MFA step for users who
    still owe one, raise 403 for the wrong role, or return None when the request may proceed."""
    if policy.kind == "public":
        return None
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not policy.mfa_exempt:
        pending = mfa_redirect(request)
        if pending is not None:
            return pending
    if policy.kind == "roles" and request.user.role not in policy.roles:
        raise PermissionDenied
    return None


def _apply[ViewT: Callable[..., Any]](view: ViewT, policy: AccessPolicy) -> ViewT:
    """Wrap `view` (never mark it in place, so a shared view can't become public by accident)."""

    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
        denied = check_access(request, policy)
        if denied is not None:
            return denied
        return view(request, *args, **kwargs)

    setattr(wrapper, ACCESS_ATTR, policy)
    return wrapper  # type: ignore[return-value]  # same call signature as `view`


def public_view[ViewT: Callable[..., Any]](view: ViewT) -> ViewT:
    """Reachable by anyone. Only for pages that show no user data (health, login, reset)."""
    return _apply(view, PUBLIC)


def login_required_view[ViewT: Callable[..., Any]](view: ViewT) -> ViewT:
    """Reachable by any signed-in user."""
    return _apply(view, AUTHENTICATED)


def mfa_pending_view[ViewT: Callable[..., Any]](view: ViewT) -> ViewT:
    """Reachable by any signed-in user before their MFA step. Only for MFA setup and verify."""
    return _apply(view, MFA_PENDING)


def role_required[ViewT: Callable[..., Any]](
    *roles: Role,
) -> Callable[[ViewT], ViewT]:
    """Reachable only by signed-in users with one of `roles`."""
    if not roles:
        raise ImproperlyConfigured("role_required needs at least one role.")
    policy = AccessPolicy("roles", frozenset(str(r) for r in roles))

    def decorator(view: ViewT) -> ViewT:
        return _apply(view, policy)

    return decorator


class RoleRequiredMixin:
    """Class-based view version of `role_required`. Put it first in the bases."""

    allowed_roles: ClassVar[Iterable[Role]] = ()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        mro = cls.__mro__
        if View in mro and mro.index(View) < mro.index(RoleRequiredMixin):
            # View.dispatch doesn't call super(), so the mixin's check would never run.
            raise ImproperlyConfigured(
                f"{cls.__name__}: put RoleRequiredMixin before View in the base classes."
            )
        if cls.allowed_roles:
            setattr(
                cls,
                ACCESS_ATTR,
                AccessPolicy("roles", frozenset(str(r) for r in cls.allowed_roles)),
            )

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        policy = getattr(type(self), ACCESS_ATTR, None)
        if policy is None:
            raise ImproperlyConfigured(f"{type(self).__name__} must set allowed_roles.")
        denied = check_access(request, policy)
        if denied is not None:
            return denied
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]
