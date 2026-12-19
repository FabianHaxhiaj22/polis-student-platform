import pytest
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from tests.factories import UserFactory


@pytest.mark.django_db
def test_password_similar_to_the_users_name_is_refused() -> None:
    user = UserFactory(name="Arta Kelmendi Synthetic")
    with pytest.raises(ValidationError):
        validate_password("ArtaKelmendiSynthetic", user)


@pytest.mark.django_db
def test_password_similar_to_the_users_email_is_refused() -> None:
    user = UserFactory(email="dritan.synthetic@polis-demo.example")
    with pytest.raises(ValidationError):
        validate_password("dritan.synthetic@polis", user)


@pytest.mark.django_db
def test_unrelated_strong_password_is_accepted() -> None:
    user = UserFactory(name="Arta Kelmendi Synthetic")
    validate_password("violet-harbour-quantum-47", user)
