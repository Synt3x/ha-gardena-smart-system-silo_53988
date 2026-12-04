"""Buttons for GARDENA SILENO gen 1."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GardenaConfigEntry
from .entity import GardenaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GardenaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            ParkUntilNextSchedule(coordinator),
            ParkUntilFurtherNotice(coordinator),
            RefreshState(coordinator),
        ]
    )


class ParkUntilNextSchedule(GardenaEntity, ButtonEntity):
    _attr_translation_key = "park_until_next_schedule"
    _requires_mower_online = True

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "park_until_next_schedule")

    async def async_press(self) -> None:
        await self.mower_park_until_next_schedule()


class ParkUntilFurtherNotice(GardenaEntity, ButtonEntity):
    _attr_translation_key = "park_until_further_notice"
    _requires_mower_online = True

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "park_until_further_notice")

    async def async_press(self) -> None:
        await self.mower_park_until_further_notice()


class RefreshState(GardenaEntity, ButtonEntity):
    """Read the full state from the gateway again."""

    _attr_translation_key = "refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
