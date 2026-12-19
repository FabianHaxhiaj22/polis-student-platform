"""Campus map pages: pins, highlight, missing objects, and no personal data."""

import pytest
from django.test import Client
from django.urls import reverse

from tests.factories import (
    CourseFactory,
    EnrolmentFactory,
    RoomFactory,
    StudentFactory,
    TimetableSlotFactory,
)


@pytest.mark.django_db
def test_room_page_highlights_its_pin_with_dot_decimals(client: Client, student) -> None:
    room = RoomFactory(code="R-HERE", floor=2, map_x="12.50", map_y="80.25")
    RoomFactory(building=room.building, code="R-NEAR", floor=2, map_x="60", map_y="24")
    client.force_login(student)

    body = client.get(reverse("campus:room", args=[room.pk])).content.decode()

    assert 'cx="12.50"' in body
    assert 'cy="80.25"' in body
    assert body.count('aria-current="location"') >= 1
    assert "R-NEAR" in body
    assert "fill-rose-600" in body


@pytest.mark.django_db
def test_room_without_a_pin_is_listed_but_not_drawn(client: Client, student) -> None:
    room = RoomFactory(code="R-NOPIN", map_x=None, map_y=None)
    client.force_login(student)

    body = client.get(reverse("campus:room", args=[room.pk])).content.decode()

    assert "R-NOPIN" in body
    assert "no pin yet" in body
    assert "<circle" not in body


@pytest.mark.django_db
def test_missing_room_building_or_floor_is_404(client: Client, student) -> None:
    room = RoomFactory(floor=1)
    client.force_login(student)

    assert client.get(reverse("campus:room", args=[room.pk + 999])).status_code == 404
    assert client.get(reverse("campus:floor", args=[room.building_id + 999, 1])).status_code == 404
    assert client.get(reverse("campus:floor", args=[room.building_id, 7])).status_code == 404


@pytest.mark.django_db
def test_room_page_shows_no_lessons_or_people(client: Client, student) -> None:
    other = StudentFactory(name="Hidden Person")
    course = CourseFactory(code="SECRET9", title="Hidden Course")
    EnrolmentFactory(student=other, course=course)
    slot = TimetableSlotFactory(course=course)
    client.force_login(student)

    body = client.get(reverse("campus:room", args=[slot.room.pk])).content.decode()

    for text in ("SECRET9", "Hidden Course", "Hidden Person", course.professor.name):
        assert text not in body


@pytest.mark.django_db
def test_floor_tabs_and_htmx_fragment(client: Client, student) -> None:
    room = RoomFactory(floor=1)
    RoomFactory(building=room.building, floor=2)
    client.force_login(student)
    url = reverse("campus:floor", args=[room.building_id, 2])

    full = client.get(url).content.decode()
    part = client.get(url, headers={"HX-Request": "true"}).content.decode()

    assert "<html" in full
    assert "<html" not in part
    assert "Floor 1" in part
    assert "<svg" in part


@pytest.mark.django_db
def test_map_home_with_and_without_rooms(client: Client, student) -> None:
    client.force_login(student)
    assert "No rooms have been added yet" in client.get(reverse("campus:map")).content.decode()

    RoomFactory(code="MAPR1")
    assert "MAPR1" in client.get(reverse("campus:map")).content.decode()
