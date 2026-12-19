from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Role(models.TextChoices):
    STUDENT = "student", _("Student")
    PROFESSOR = "professor", _("Professor")
    ADMIN = "admin", _("Admin")


def normalize_email_address(email: str) -> str:
    """Emails are matched case-insensitively, so store them lower-cased and trimmed."""
    return email.strip().lower()


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def get_by_natural_key(self, username: str | None) -> "User":
        return self.get(email=normalize_email_address(username or ""))

    def create_user(
        self, email: str, name: str, password: str | None = None, **extra: Any
    ) -> "User":
        if not email:
            raise ValueError("Users must have an email address.")
        user = self.model(email=normalize_email_address(email), name=name, **extra)
        user.set_password(password)  # None gives an unusable password
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_superuser(
        self, email: str, name: str, password: str | None = None, **extra: Any
    ) -> "User":
        """Used by `manage.py createsuperuser`: creates an admin-role account."""
        extra["role"] = Role.ADMIN
        return self.create_user(email, name, password, **extra)


class User(AbstractBaseUser):
    """A platform account. The role decides which pages it may reach (apps/core/permissions.py).

    There is no is_staff/is_superuser and no Django admin site: the role is the only source
    of authority, so there is exactly one thing to check and test.
    """

    email = models.EmailField(_("email"), max_length=254, unique=True)
    name = models.CharField(_("name"), max_length=150)
    role = models.CharField(_("role"), max_length=16, choices=Role, default=Role.STUDENT)
    is_active = models.BooleanField(_("active"), default=True)
    mfa_enabled = models.BooleanField(_("MFA enabled"), default=False)
    date_joined = models.DateTimeField(_("date joined"), default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        constraints: ClassVar = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values), name="accounts_user_role_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} <{self.email}>"

    def clean(self) -> None:
        super().clean()
        self.email = normalize_email_address(self.email)

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.email = normalize_email_address(self.email)
        super().save(*args, **kwargs)

    def get_full_name(self) -> str:
        return self.name

    def get_short_name(self) -> str:
        return self.name

    @property
    def is_student(self) -> bool:
        return self.role == Role.STUDENT

    @property
    def is_professor(self) -> bool:
        return self.role == Role.PROFESSOR

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN


class RecoveryCode(models.Model):
    """A one-time code for logging in without the authenticator app (apps/accounts/mfa.py).

    Only a SHA-256 hash is stored. The codes are random (50 bits), so a slow password hash
    isn't needed; a used code keeps its row with `used_at` set.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["user", "code_hash"], name="unique_recovery_code"),
        ]

    def __str__(self) -> str:
        return f"recovery code {self.pk} of user {self.user_id}"
