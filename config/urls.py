"""Root URL configuration.

Deny by default: every URL added here must get a row in tests/security/test_access_matrix.py.
"""

from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
]
