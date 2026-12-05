"""Binary sensors for GARDENA SILENO gen 1."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GardenaConfigEntry
from .decode import decode_paused_until, get_value, lb_value, mower_status
from .entity import GardenaEntity

Data = dict[str, Any]


def _problem(data: Data) -> bool | None:
    """Active error: error status, or a non-zero current error code."""
    status = mower_status(data)
    if status and status.activity == "error":
        return True
    codes = get_value(data, "device/0/error_code")
    if isinstance(codes, list):
        return any(code for code in codes)
    return False if status else None


def _problem_attrs(data: Data) -> dict[str, Any] | None:
    """The mower's current error codes (device/0/error_code). [0] = none."""
    codes = get_value(data, "device/0/error_code")
    return {"error_codes": codes} if isinstance(codes, list) else None


def _charging(data: Data) -> bool | None:
    """Status 3 is the only charging status; None while the status is unknown."""
    status = mower_status(data)
    return None if status is None else status.state == "charging"


def _schedule_paused(data: Data) -> bool | None:
    raw = lb_value(data, "action_paused_until_1")
    if raw is None:
        return None
    return decode_paused_until(raw) is not None


@dataclass(frozen=True, kw_only=True)
class GardenaBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[Data], bool | None]
    attrs_fn: Callable[[Data], dict[str, Any] | None] = lambda data: None
    requires_online: bool = False
    # Off while the mower is in winter storage.
    off_in_winter: bool = False


BINARY_SENSORS: tuple[GardenaBinaryDescription, ...] = (
    GardenaBinaryDescription(
        key="problem",
        translation_key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        requires_online=True,
        off_in_winter=True,
        value_fn=_problem,
        attrs_fn=_problem_attrs,
    ),
    GardenaBinaryDescription(
        key="charging",
        translation_key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        requires_online=True,
        off_in_winter=True,
        value_fn=_charging,
    ),
    GardenaBinaryDescription(
        key="schedule_paused",
        translation_key="schedule_paused",
        value_fn=_schedule_paused,
    ),
    GardenaBinaryDescription(
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: get_value(d, "connection_status/0/online"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GardenaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        GardenaBinarySensor(coordinator, description) for description in BINARY_SENSORS
    )


class GardenaBinarySensor(GardenaEntity, BinarySensorEntity):
    entity_description: GardenaBinaryDescription

    def __init__(self, coordinator, description: GardenaBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._requires_mower_online = description.requires_online

    @property
    def _winter_off(self) -> bool:
        return self.entity_description.off_in_winter and self.winter_storage

    @property
    def is_on(self) -> bool | None:
        if self._winter_off:
            return False
        return self.entity_description.value_fn(self.device_data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._winter_off:
            return None
        return self.entity_description.attrs_fn(self.device_data)
