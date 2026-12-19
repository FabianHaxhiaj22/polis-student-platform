"""Test data factories. Synthetic only: `.example` emails (RFC 2606), made-up names."""

from typing import Any

import factory

from apps.accounts.models import Role, User

# Dummy password for test accounts only; never used outside the test database.
TEST_PASSWORD = "correct-horse-battery-staple-42"  # gitleaks:allow


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@polis-test.example")
    name = factory.Sequence(lambda n: f"Test User {n}")
    role = Role.STUDENT
    is_active = True

    @factory.post_generation
    def password(obj: User, create: bool, extracted: str | None, **kwargs: Any) -> None:
        obj.set_password(extracted or TEST_PASSWORD)
        if create:
            obj.save(update_fields=["password"])


class StudentFactory(UserFactory):
    role = Role.STUDENT


class ProfessorFactory(UserFactory):
    role = Role.PROFESSOR


class AdminFactory(UserFactory):
    role = Role.ADMIN
