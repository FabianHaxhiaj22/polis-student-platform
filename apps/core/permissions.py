"""The one place that decides who may reach a view.

M0 has only `public_view`. M1 adds the role checks (login required, student, professor,
admin) here. Every view must carry exactly one of these decorators or mixins; the access
matrix test fails for any URL whose view has no `ACCESS_ATTR` marker.
"""

from collections.abc import Callable

ACCESS_ATTR = "access_policy"
PUBLIC = "public"


def public_view[ViewT: Callable[..., object]](view: ViewT) -> ViewT:
    """Mark a view as reachable by anyone, including anonymous users.

    Only for pages that show no user data (health check, login, password reset).
    """
    setattr(view, ACCESS_ATTR, PUBLIC)
    return view
