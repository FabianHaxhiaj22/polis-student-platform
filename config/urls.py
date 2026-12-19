"""Root URL configuration.

Deny by default: every URL added here must get a row in tests/security/test_access_matrix.py,
and its view must carry a policy from apps/core/permissions.py.
"""

from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("campus/", include("apps.campus.urls")),
    path("", include("apps.timetable.urls")),
    path("courses/", include("apps.courses.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("staff/users/", include("apps.accounts.staff_urls")),
]
