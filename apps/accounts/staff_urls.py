"""Account actions for admins, under /staff/users/."""

from django.urls import path

from apps.core.permissions import role_required

from . import views
from .models import Role

app_name = "account_admin"

urlpatterns = [
    path("mfa-reset/", role_required(Role.ADMIN)(views.mfa_reset), name="mfa_reset"),
]
