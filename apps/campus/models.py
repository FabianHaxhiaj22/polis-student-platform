"""Buildings and rooms. A room's pin is stored as a percentage of its building's floor plan."""

from typing import ClassVar
from uuid import uuid4

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


def floor_plan_path(instance: "Building", filename: str) -> str:
    """A random name: the uploaded file name never reaches the storage path."""
    extension = filename.rsplit(".", 1)[-1].lower()
    if "." not in filename or extension not in ("png", "jpg"):
        extension = "bin"
    return f"floor-plans/{uuid4().hex}.{extension}"


class Building(models.Model):
    name = models.CharField(_("name"), max_length=100, unique=True)
    map_image = models.FileField(_("floor plan"), upload_to=floor_plan_path, blank=True)

    def __str__(self) -> str:
        return self.name


PIN_LIMITS = [MinValueValidator(0), MaxValueValidator(100)]


class Room(models.Model):
    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="rooms")
    code = models.CharField(_("code"), max_length=16)
    floor = models.SmallIntegerField(_("floor"))
    capacity = models.PositiveSmallIntegerField(_("capacity"))
    map_x = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, validators=PIN_LIMITS
    )
    map_y = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, validators=PIN_LIMITS
    )

    class Meta:
        constraints: ClassVar = [
            models.UniqueConstraint(fields=["building", "code"], name="unique_room_per_building"),
            models.CheckConstraint(condition=models.Q(capacity__gt=0), name="room_capacity_gt_0"),
            models.CheckConstraint(
                condition=models.Q(map_x__gte=0, map_x__lte=100) | models.Q(map_x__isnull=True),
                name="room_map_x_percent",
            ),
            models.CheckConstraint(
                condition=models.Q(map_y__gte=0, map_y__lte=100) | models.Q(map_y__isnull=True),
                name="room_map_y_percent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.building})"
