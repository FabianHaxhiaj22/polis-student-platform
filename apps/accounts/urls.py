from django.urls import path

from apps.core.permissions import login_required_view, mfa_pending_view, public_view

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", public_view(views.LoginView.as_view()), name="login"),
    # Public: with an expired session, "Log out" must just land on the login page. Requiring
    # login here would send the user through login and back to a GET on logout (405).
    path("logout/", public_view(views.LogoutView.as_view()), name="logout"),
    path("mfa/", login_required_view(views.mfa_overview), name="mfa"),
    path("mfa/setup/", mfa_pending_view(views.mfa_setup), name="mfa_setup"),
    path("mfa/verify/", mfa_pending_view(views.mfa_verify), name="mfa_verify"),
    path(
        "mfa/recovery-codes/",
        login_required_view(views.mfa_recovery_codes),
        name="mfa_recovery_codes",
    ),
    path(
        "password-reset/",
        public_view(views.PasswordResetView.as_view()),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        public_view(views.PasswordResetDoneView.as_view()),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        public_view(views.PasswordResetConfirmView.as_view()),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        public_view(views.PasswordResetCompleteView.as_view()),
        name="password_reset_complete",
    ),
]
