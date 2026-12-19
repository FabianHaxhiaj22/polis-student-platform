from typing import Any

from .models import Building, Room


def floors_of(building: Building) -> list[int]:
    return sorted(set(building.rooms.values_list("floor", flat=True)))


def floor_context(building: Building, floor: int, current: Room | None) -> dict[str, Any]:
    rooms = list(building.rooms.filter(floor=floor).order_by("code"))
    return {
        "building": building,
        "floor": floor,
        "rooms": rooms,
        "pinned": [r for r in rooms if r.map_x is not None and r.map_y is not None],
        "current": current,
    }
