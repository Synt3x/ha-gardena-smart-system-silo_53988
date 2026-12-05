"""Sensors for GARDENA SILENO gen 1."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import GardenaConfigEntry
from .decode import (
    ERROR_CODES,
    GEN1_STATUS,
    NEXT_START_SOURCE,
    UNKNOWN_ERROR,
    decode_lawn_coverage,
    decode_paused_until,
    decode_position,
    decode_schedule,
    decode_start_command,
    decode_version_bytes,
    error_key,
    get_value,
    hexdump,
    last_contact_ts,
    lb_value,
    local_naive_from_epoch,
    mower_status,
    timed_run_end_ts,
)
from .entity import GardenaEntity

Data = dict[str, Any]


def _local(naive: datetime | None) -> datetime | None:
    """The mower reports local wall-clock time; attach Home Assistant's time zone."""
    return naive.replace(tzinfo=dt_util.get_default_time_zone()) if naive else None


def _start(data: Data, name: str) -> int | None:
    """A field of the last start command. None after a park (all zeros)."""
    command = decode_start_command(lb_value(data, "mower_timer_with_distance"))
    if command is None or command.seconds == 0:
        return None
    return getattr(command, name)


def _mowing_ends(data: Data) -> datetime | None:
    """When the current timed run ends. Shown as "in 42 minutes" in the UI."""
    end = timed_run_end_ts(data)
    if end is None:
        return None
    when = dt_util.utc_from_timestamp(end)
    return when if when > dt_util.utcnow() else None


def _status(data: Data) -> str | None:
    status = mower_status(data)
    return status.state if status else None


def _last_error(data: Data) -> str | None:
    return error_key(lb_value(data, "last_error_code"))


def _paused_until(data: Data) -> datetime | None:
    paused = decode_paused_until(lb_value(data, "action_paused_until_1"))
    return _local(paused.when) if paused else None


def _paused_attrs(data: Data) -> dict[str, Any]:
    paused = decode_paused_until(lb_value(data, "action_paused_until_1"))
    return {"indefinitely": bool(paused and paused.indefinitely)}


def _schedule_attrs(data: Data) -> dict[str, Any]:
    entries = decode_schedule(lb_value(data, "schedule_config")) or []
    return {"entries": [asdict(entry) for entry in entries]}


def _coverage(data: Data) -> int | None:
    areas = decode_lawn_coverage(lb_value(data, "starting_points"))
    return None if areas is None else sum(1 for area in areas if area.enabled)


def _coverage_attrs(data: Data) -> dict[str, Any]:
    areas = decode_lawn_coverage(lb_value(data, "starting_points")) or []
    return {
        "areas": [asdict(area) for area in areas],
        "note": "Layout inferred from live data and the SILENO manual (Lawn coverage).",
    }


def _position_value(data: Data, field: str) -> float | None:
    """LONA position. Only LONA mowers report it, about every 3 s while mowing."""
    position = decode_position(lb_value(data, "position"))
    return getattr(position, field) if position else None


# Default for winter_value: show the last known value.
_LAST_KNOWN = object()

RAW_FIELDS = (
    "settings_report",
    "settings_control",
    "lona",
    "lona_status",
    "lona_control",
    "lona_mcu_fw_version",
    "lona_mcu_boot_fw_version",
    "starting_points",
    "schedule_config",
    "action_paused_until_1",
    "timestamp_next_start",
    "mower_timer_with_distance",
    "data_download",
)


@dataclass(frozen=True, kw_only=True)
class GardenaSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Data], Any]
    attrs_fn: Callable[[Data], dict[str, Any] | None] = lambda data: None
    requires_online: bool = False
    # Keep showing the last value when the mower stops reporting (position).
    keep_last: bool = False
    # Shown instead of a stale value while the mower is in winter storage.
    winter_value: Any = _LAST_KNOWN


SENSORS: tuple[GardenaSensorDescription, ...] = (
    GardenaSensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        requires_online=True,
        winter_value=None,
        value_fn=lambda d: lb_value(d, "battery_level"),
    ),
    GardenaSensorDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=sorted({*(s.state for s in GEN1_STATUS.values()), "winter_storage"}),
        requires_online=True,
        winter_value="winter_storage",
        value_fn=_status,
        attrs_fn=lambda d: {"code": lb_value(d, "status")},
    ),
    GardenaSensorDescription(
        key="last_error",
        translation_key="last_error",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=sorted({*ERROR_CODES.values(), UNKNOWN_ERROR}),
        value_fn=_last_error,
        attrs_fn=lambda d: {
            "code": lb_value(d, "last_error_code"),
            "note": "Probable meaning, based on Husqvarna's Automower error numbering.",
        },
    ),
    GardenaSensorDescription(
        key="last_error_time",
        translation_key="last_error_time",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _local(local_naive_from_epoch(lb_value(d, "timestamp_last_error_code"))),
    ),
    GardenaSensorDescription(
        key="next_start",
        translation_key="next_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        winter_value=None,
        value_fn=lambda d: _local(local_naive_from_epoch(lb_value(d, "timestamp_next_start"))),
        attrs_fn=lambda d: {
            "source": NEXT_START_SOURCE.get(lb_value(d, "source_for_next_start"), "unknown")
        },
    ),
    GardenaSensorDescription(
        key="mowing_ends",
        translation_key="mowing_ends",
        device_class=SensorDeviceClass.TIMESTAMP,
        winter_value=None,
        value_fn=_mowing_ends,
    ),
    GardenaSensorDescription(
        key="paused_until",
        translation_key="paused_until",
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_paused_until,
        attrs_fn=_paused_attrs,
    ),
    GardenaSensorDescription(
        key="lawn_coverage",
        translation_key="lawn_coverage",
        value_fn=_coverage,
        attrs_fn=_coverage_attrs,
    ),
    GardenaSensorDescription(
        key="cutting_time",
        translation_key="cutting_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: lb_value(d, "cutting_time"),
    ),
    GardenaSensorDescription(
        key="running_time",
        translation_key="running_time",
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: lb_value(d, "running_time"),
    ),
    GardenaSensorDescription(
        key="charging_cycles",
        translation_key="charging_cycles",
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: lb_value(d, "charging_cycles"),
    ),
    GardenaSensorDescription(
        key="collisions",
        translation_key="collisions",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: lb_value(d, "collisions"),
    ),
    GardenaSensorDescription(
        key="latitude",
        translation_key="latitude",
        # The Position marker shows the same; each of these writes a row every 3 s.
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        native_unit_of_measurement="°",
        suggested_display_precision=6,
        keep_last=True,
        value_fn=lambda d: _position_value(d, "latitude"),
    ),
    GardenaSensorDescription(
        key="longitude",
        translation_key="longitude",
        # The Position marker shows the same; each of these writes a row every 3 s.
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        native_unit_of_measurement="°",
        suggested_display_precision=6,
        keep_last=True,
        value_fn=lambda d: _position_value(d, "longitude"),
    ),
    GardenaSensorDescription(
        key="last_contact",
        translation_key="last_contact",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: dt_util.utc_from_timestamp(ts) if (ts := last_contact_ts(d)) else None,
    ),
    GardenaSensorDescription(
        key="rf_link_quality",
        translation_key="rf_link_quality",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: lb_value(d, "rf_link_quality"),
    ),
    GardenaSensorDescription(
        key="guide_wire_length",
        translation_key="guide_wire_length",
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: lb_value(d, "guide_wire_length") or None,
    ),
    # Last start command (from the app or Home Assistant).
    GardenaSensorDescription(
        key="start_distance",
        translation_key="start_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        value_fn=lambda d: _start(d, "distance_m"),
    ),
    GardenaSensorDescription(
        key="requested_run_time",
        translation_key="requested_run_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda d: s // 60 if (s := _start(d, "seconds")) is not None else None,
    ),
    # Versions.
    *(
        GardenaSensorDescription(
            key=key,
            translation_key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=enabled,
            value_fn=fn,
        )
        # Static values; the rarely needed ones are off by default.
        for key, enabled, fn in (
            ("software_version", True, lambda d: get_value(d, "device/0/software_version")),
            ("mainboard_version", False, lambda d: lb_value(d, "mainboard_version")),
            ("mmi_version", False, lambda d: lb_value(d, "mmi_version")),
            (
                "lona_version",
                True,
                lambda d: decode_version_bytes(lb_value(d, "lona_mcu_fw_version")),
            ),
            (
                "lona_boot_version",
                False,
                lambda d: decode_version_bytes(lb_value(d, "lona_mcu_boot_fw_version")),
            ),
        )
    ),
    # Extra diagnostics, hidden by default.
    GardenaSensorDescription(
        key="status_message",
        translation_key="status_message",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: get_value(d, "lemonbeat_status_message/0/code"),
        attrs_fn=lambda d: {
            name: get_value(d, f"lemonbeat_status_message/0/{name}")
            for name in ("level", "type", "data")
        },
    ),
    *(
        GardenaSensorDescription(
            key=key,
            translation_key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            device_class=SensorDeviceClass.DURATION if unit else None,
            native_unit_of_measurement=unit,
            value_fn=fn,
        )
        for key, unit, fn in (
            (
                "internal_connection_state",
                None,
                lambda d: lb_value(d, "internal_connection_state"),
            ),
            ("utc_offset", None, lambda d: get_value(d, "device/0/utc_offset")),
            ("position_timer", UnitOfTime.SECONDS, lambda d: lb_value(d, "position_timer")),
            # How often the mower reports its position while the timer runs.
            (
                "position_update_interval",
                UnitOfTime.MILLISECONDS,
                lambda d: lb_value(d, "position_update_interval"),
            ),
        )
    ),
    GardenaSensorDescription(
        key="settings_raw",
        translation_key="settings_raw",
        entity_registry_enabled_default=False,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: hexdump(lb_value(d, "settings_report")),
        attrs_fn=lambda d: {name: hexdump(lb_value(d, name)) for name in RAW_FIELDS},
    ),
)


# Its state is text built from translated weekday names: see ScheduleSensor.
SCHEDULE = GardenaSensorDescription(
    key="schedule",
    translation_key="schedule",
    value_fn=lambda d: decode_schedule(lb_value(d, "schedule_config")),
    attrs_fn=_schedule_attrs,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GardenaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(GardenaSensor(coordinator, description) for description in SENSORS),
            ScheduleSensor(coordinator, SCHEDULE),
        ]
    )


class GardenaSensor(GardenaEntity, SensorEntity):
    entity_description: GardenaSensorDescription
    # Bulky or static attributes are not written to the recorder history.
    _unrecorded_attributes = frozenset({"entries", "areas", "note", *RAW_FIELDS})

    def __init__(self, coordinator, description: GardenaSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._requires_mower_online = description.requires_online
        self._last_value: Any = None

    @property
    def _winter_override(self) -> bool:
        return self.entity_description.winter_value is not _LAST_KNOWN and self.winter_storage

    @property
    def native_value(self) -> Any:
        if self._winter_override:
            return self.entity_description.winter_value
        value = self.entity_description.value_fn(self.device_data)
        if self.entity_description.keep_last:
            if value is None:
                return self._last_value
            self._last_value = value
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._winter_override:
            return None
        return self.entity_description.attrs_fn(self.device_data)


class ScheduleSensor(GardenaSensor):
    """The schedule as text, with weekdays in Home Assistant's language."""

    @property
    def native_value(self) -> str | None:
        entries = self.entity_description.value_fn(self.device_data)
        if entries is None:
            return None
        texts = self.coordinator.texts

        def text(key: str, default: str) -> str:
            return texts.get(f"sensor.schedule.state.{key}", default)

        if not entries:
            return text("none", "None")
        names = {day: text(day.lower(), day) for entry in entries for day in entry.weekdays}
        names["no_days"] = text("no_days", "no days")
        # A sensor state holds at most 255 characters.
        return "; ".join(entry.summary(names) for entry in entries)[:255]
