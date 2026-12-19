"""Download links are signed, short-lived and made for one user."""

import pytest
import time_machine
from django.test import override_settings

from apps.courses.signing import make_file_token, read_file_token
from tests.factories import MaterialFactory, StudentFactory

pytestmark = pytest.mark.django_db


def test_a_token_opens_for_the_user_it_was_made_for() -> None:
    student = StudentFactory()
    material = MaterialFactory()

    assert read_file_token(make_file_token(material, student), student) == material.pk


def test_a_token_is_useless_to_another_user() -> None:
    material = MaterialFactory()
    token = make_file_token(material, StudentFactory())

    assert read_file_token(token, StudentFactory()) is None


def test_a_tampered_or_garbage_token_is_refused() -> None:
    student = StudentFactory()
    token = make_file_token(MaterialFactory(), student)

    assert read_file_token(token[:-2] + "xx", student) is None
    assert read_file_token("not-a-token", student) is None
    assert read_file_token("", student) is None


@override_settings(MATERIAL_URL_MAX_AGE=300)
def test_a_token_expires() -> None:
    student = StudentFactory()
    with time_machine.travel("2026-12-20 10:00:00+00:00", tick=False) as clock:
        token = make_file_token(MaterialFactory(), student)
        clock.shift(299)
        assert read_file_token(token, student) is not None
        clock.shift(2)
        assert read_file_token(token, student) is None


def test_a_token_from_another_purpose_is_refused() -> None:
    from django.core import signing

    student = StudentFactory()
    material = MaterialFactory()
    other = signing.dumps({"m": material.pk, "u": student.pk}, salt="something-else")

    assert read_file_token(other, student) is None
