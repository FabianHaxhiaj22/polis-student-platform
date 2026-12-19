"""The permission helper and the deny-by-default middleware."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse
from django.test import Client
from django.urls import include, path
from django.views import View

from apps.accounts.models import Role, User
from apps.core.permissions import (
    AccessPolicy,
    RoleRequiredMixin,
    get_access_policy,
    login_required_view,
    public_view,
    role_required,
)


def unmarked_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("should never be shown")


@role_required(Role.PROFESSOR, Role.ADMIN)
def staff_only_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("ok")


class ProfessorOnlyView(RoleRequiredMixin, View):
    allowed_roles = (Role.PROFESSOR,)

    def get(self, request: HttpRequest) -> HttpResponse:
        return HttpResponse("ok")


class OverridesDispatchView(RoleRequiredMixin, View):
    """A mixin whose check never runs: dispatch is overridden without calling super()."""

    allowed_roles = (Role.ADMIN,)

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        return HttpResponse("should never be shown")


urlpatterns = [
    path("accounts/", include("apps.accounts.urls")),  # LOGIN_URL must resolve
    path("unmarked/", unmarked_view, name="unmarked"),
    path("staff-only/", staff_only_view, name="staff_only"),
    path("professor-cbv/", ProfessorOnlyView.as_view(), name="professor_cbv"),
    path("overrides-dispatch/", OverridesDispatchView.as_view(), name="overrides_dispatch"),
]

pytestmark = pytest.mark.urls("tests.core.test_permissions")


@pytest.mark.django_db
def test_middleware_refuses_view_without_policy_even_for_admins(
    client: Client, admin_user: User
) -> None:
    assert client.get("/unmarked/").status_code == 403
    client.force_login(admin_user)
    response = client.get("/unmarked/")
    assert response.status_code == 403
    assert b"should never be shown" not in response.content


@pytest.mark.django_db
def test_role_required_redirects_anonymous_to_login(client: Client) -> None:
    response = client.get("/staff-only/")
    assert response.status_code == 302
    assert response["Location"].startswith("/accounts/login/?next=/staff-only/")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "expected"), [("student", 403), ("professor", 200), ("admin_user", 200)]
)
def test_role_required_allows_only_listed_roles(
    client_for: object, kind: str, expected: int
) -> None:
    assert client_for(kind).get("/staff-only/").status_code == expected  # type: ignore[operator]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "expected"),
    [("anonymous", 302), ("student", 403), ("admin_user", 403), ("professor", 200)],
)
def test_role_required_mixin(client_for: object, kind: str, expected: int) -> None:
    assert client_for(kind).get("/professor-cbv/").status_code == expected  # type: ignore[operator]


@pytest.mark.django_db
def test_inactive_user_session_is_treated_as_anonymous(client: Client, professor: User) -> None:
    client.force_login(professor)
    professor.is_active = False
    professor.save()
    assert client.get("/staff-only/").status_code == 302


def test_policies_are_recorded_on_views() -> None:
    assert get_access_policy(staff_only_view) == AccessPolicy(
        "roles", frozenset({"professor", "admin"})
    )
    assert get_access_policy(ProfessorOnlyView.as_view()) == AccessPolicy(
        "roles", frozenset({"professor"})
    )
    assert get_access_policy(public_view(unmarked_view)).kind == "public"
    assert get_access_policy(login_required_view(unmarked_view)).kind == "authenticated"
    assert get_access_policy(unmarked_view) is None


def test_role_required_needs_a_role() -> None:
    with pytest.raises(ImproperlyConfigured):
        role_required()


@pytest.mark.django_db
def test_mixin_without_roles_is_refused(rf: object, student: User) -> None:
    class Forgotten(RoleRequiredMixin, View):
        def get(self, request: HttpRequest) -> HttpResponse:
            return HttpResponse("ok")

    request = rf.get("/")  # type: ignore[attr-defined]
    request.user = student
    with pytest.raises(ImproperlyConfigured):
        Forgotten.as_view()(request)


@pytest.mark.django_db
@pytest.mark.parametrize(("kind", "expected"), [("anonymous", 302), ("student", 403)])
def test_middleware_enforces_the_policy_even_if_the_mixin_never_runs(
    client_for: object, kind: str, expected: int
) -> None:
    response = client_for(kind).get("/overrides-dispatch/")  # type: ignore[operator]
    assert response.status_code == expected
    assert b"should never be shown" not in response.content


def test_mixin_after_view_in_the_bases_is_refused_at_class_creation() -> None:
    with pytest.raises(ImproperlyConfigured, match="before View"):

        class WrongOrder(View, RoleRequiredMixin):  # type: ignore[misc]
            allowed_roles = (Role.PROFESSOR,)
