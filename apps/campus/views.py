"""Campus map. Rooms are campus information, not personal data, so every signed-in user may
look at any room. These pages never show who has a lesson in a room."""

from django.db.models import Min, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from apps.core.http import wants_fragment
from apps.core.permissions import login_required_view

from .models import Building, Room
from .services import floor_context, floors_of


def _buildings_with_rooms() -> QuerySet[Building]:
    return (
        Building.objects.annotate(first_floor=Min("rooms__floor"))
        .filter(first_floor__isnull=False)
        .order_by("name")
    )


def _render_floor(
    request: HttpRequest, building: Building, floor: int, current: Room | None
) -> HttpResponse:
    context = floor_context(building, floor, current)
    context["floors"] = floors_of(building)
    fragment = wants_fragment(request)
    template = "campus/partials/floor_panel.html" if fragment else "campus/map.html"
    if not fragment:
        context["buildings"] = _buildings_with_rooms()
    response = render(request, template, context)
    response["Vary"] = "HX-Request, HX-Boosted, HX-History-Restore-Request"
    return response


@login_required_view
@require_safe
def campus_map(request: HttpRequest) -> HttpResponse:
    """The first building's lowest floor."""
    building = _buildings_with_rooms().first()
    if building is None:
        return render(request, "campus/map.html", {"buildings": [], "building": None})
    lowest = building.rooms.aggregate(low=Min("floor"))["low"]
    return _render_floor(request, building, lowest, None)


@login_required_view
@require_safe
def floor(request: HttpRequest, pk: int, floor: int) -> HttpResponse:
    building = get_object_or_404(Building, pk=pk)
    if not building.rooms.filter(floor=floor).exists():
        raise Http404
    return _render_floor(request, building, floor, None)


@login_required_view
@require_safe
def room(request: HttpRequest, pk: int) -> HttpResponse:
    """One room, shown on its floor plan with its pin highlighted."""
    found = get_object_or_404(Room.objects.select_related("building"), pk=pk)
    return _render_floor(request, found.building, found.floor, found)
