from decimal import Decimal

import pytest
from django.db import IntegrityError

from tests.factories import BuildingFactory, RoomFactory


@pytest.mark.django_db
def test_building_names_are_unique() -> None:
    BuildingFactory(name="Block")
    with pytest.raises(IntegrityError):
        BuildingFactory(name="Block")


@pytest.mark.django_db
def test_room_code_is_unique_per_building() -> None:
    room = RoomFactory(code="A1")
    RoomFactory(code="A1")  # another building
    with pytest.raises(IntegrityError):
        RoomFactory(code="A1", building=room.building)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fields",
    [
        {"capacity": 0},
        {"map_x": Decimal("-1")},
        {"map_x": Decimal("101")},
        {"map_y": Decimal("101")},
    ],
)
def test_room_values_are_checked_by_the_database(fields: dict[str, object]) -> None:
    with pytest.raises(IntegrityError):
        RoomFactory(**fields)
