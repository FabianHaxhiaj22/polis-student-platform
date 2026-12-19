from django.urls import path

from apps.core.permissions import public_view

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", public_view(views.LoginView.as_view()), name="login"),
    # Public: with an expired session, "Log out" must just land on the login page. Requiring
    # login here would send the user through login and back to a GET on logout (405).
    path("logout/", public_view(views.LogoutView.as_view()), name="logout"),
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
