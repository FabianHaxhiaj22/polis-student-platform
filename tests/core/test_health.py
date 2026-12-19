from unittest import mock

import pytest
from django.db import DatabaseError
from django.test import Client
from django.urls import reverse


@pytest.mark.django_db
def test_health_page_reports_ok_when_database_answers(client: Client) -> None:
    response = client.get(reverse("core:health"))

    assert response.status_code == 200
    assert b'data-check="database">OK<' in response.content
    assert "no-cache" in response["Cache-Control"]


@pytest.mark.django_db
def test_health_page_returns_503_when_database_is_down(client: Client) -> None:
    with mock.patch("apps.core.views.connection.cursor", side_effect=DatabaseError("down")):
        response = client.get(reverse("core:health"))

    assert response.status_code == 503
    assert b'data-check="database">Unavailable<' in response.content


@pytest.mark.django_db
def test_health_page_answers_head_for_uptime_checks(client: Client) -> None:
    response = client.head(reverse("core:health"))

    assert response.status_code == 200
    assert response.content == b""


@pytest.mark.django_db
def test_health_page_refuses_post(client: Client) -> None:
    response = client.post(reverse("core:health"))

    assert response.status_code == 405


@pytest.mark.django_db
def test_demo_badge_follows_setting(client: Client, settings: object) -> None:
    settings.DEMO_MODE = True  # type: ignore[attr-defined]
    assert b"DEMO, synthetic data" in client.get(reverse("core:health")).content

    settings.DEMO_MODE = False  # type: ignore[attr-defined]
    assert b"DEMO, synthetic data" not in client.get(reverse("core:health")).content
