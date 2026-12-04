"""Start zone selector: where the mower starts when you press Start."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import GardenaConfigEntry
from .decode import ZONE_AUTO, StartZone, is_gen1_mower, start_zones
from .entity import GardenaEntity

LABELS = {
    "sv": ("Automatiskt", "Zon {n}"),
    "en": ("Automatic", "Zone {n}"),
}
NOT_SET = {"sv": "ej inställd", "en": "not set"}


async def async_setup_entry(
    hass: HomeAssistant, entry: GardenaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        StartZoneSelect(coordinator, device_id)
        for device_id, device in coordinator.data.items()
        if is_gen1_mower(device["data"])
    )


class StartZoneSelect(GardenaEntity, SelectEntity, RestoreEntity):
    _attr_translation_key = "start_zone"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "start_zone")
        # Zone number -> zone (Automatic, 0, has none) and zone number -> label.
        # Rebuilt on every update, which also covers changed options.
        self._zones: dict[int, StartZone | None] = {ZONE_AUTO: None}
        self._labels: dict[int, str] = {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        zone = last.attributes.get("zone") if last else None
        if isinstance(zone, int):
            self.coordinator.start_zone[self.device_id] = zone
        self._build()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._build()
        super()._handle_coordinator_update()

    def _build(self) -> None:
        """The zone is stored by number; the label is only for display.

        Labels must still be unique, since the UI selects by label: two zones
        with the same name and distance get their zone number added.
        """
        language = self.hass.config.language[:2]
        automatic, generic = LABELS.get(language, LABELS["en"])
        not_set = NOT_SET.get(language, NOT_SET["en"])
        zones: dict[int, StartZone | None] = {ZONE_AUTO: None}
        labels = {ZONE_AUTO: automatic}
        for zone in start_zones(self.device_data, self.coordinator.config_entry.options):
            name = zone.name or generic.format(n=zone.number)
            detail = not_set if zone.distance_m is None else f"{zone.distance_m} m"
            label = f"{name} ({detail})"
            if label in labels.values():
                label = f"{name} ({generic.format(n=zone.number)}, {detail})"
            zones[zone.number] = zone
            labels[zone.number] = label
        self._zones, self._labels = zones, labels

    @property
    def _selected(self) -> int:
        number = self.coordinator.start_zone.get(self.device_id, ZONE_AUTO)
        return number if number in self._labels else ZONE_AUTO

    @property
    def options(self) -> list[str]:
        return list(self._labels.values())

    @property
    def current_option(self) -> str | None:
        return self._labels.get(self._selected)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        number = self._selected
        zone = self._zones.get(number)
        return {
            "zone": number,
            "distance_m": zone.distance_m if zone else 0,
            "source": "automatic" if zone is None else ("mower" if zone.from_mower else "settings"),
        }

    async def async_select_option(self, option: str) -> None:
        for number, label in self._labels.items():
            if label == option:
                self.coordinator.start_zone[self.device_id] = number
                self.async_write_ha_state()
                return
        raise ValueError(f"Unknown start zone: {option}")
