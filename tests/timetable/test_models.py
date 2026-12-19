from datetime import date, time

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from tests.factories import RoomFactory, TimetableSlotFactory


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fields",
    [
        {"start": time(10), "end": time(10)},
        {"start": time(11), "end": time(10)},
        {"weekday": 7},
        {"valid_from": date(2027, 1, 2), "valid_to": date(2027, 1, 1)},
    ],
)
def test_slot_values_are_checked_by_the_database(fields: dict[str, object]) -> None:
    with pytest.raises(IntegrityError):
        TimetableSlotFactory(**fields)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("changes", "clashes"),
    [
        ({"start": time(10), "end": time(11)}, True),
        ({"start": time(8), "end": time(12)}, True),
        ({"start": time(10, 30), "end": time(12)}, False),  # back to back
        ({"weekday": 1}, False),
        ({"valid_from": date(2027, 3, 1), "valid_to": date(2027, 6, 1)}, False),
        ({"room": None}, False),  # another room
    ],
)
def test_a_room_cannot_be_double_booked(changes: dict[str, object], clashes: bool) -> None:
    booked = TimetableSlotFactory()  # Monday 09:00-10:30, winter semester
    fields = {"room": booked.room, "course": booked.course, **changes}
    if fields["room"] is None:
        fields["room"] = RoomFactory()
    slot = TimetableSlotFactory.build(**fields)

    if clashes:
        with pytest.raises(ValidationError):
            slot.full_clean()
    else:
        slot.full_clean()
    booked.full_clean()  # a saved slot never clashes with itself
