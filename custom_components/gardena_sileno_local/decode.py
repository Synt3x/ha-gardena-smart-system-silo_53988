"""Decoders for the GARDENA smart SILENO city/life with LONA (53988, gen 1).

Pure functions without Home Assistant imports, so they can be tested alone.

Sources:
- gardena-smart-local-api (GARDENA GmbH): mowers.py, utils/schedules.py and
  schema/53988_sileno_city_life.yaml.
- Error code texts follow Husqvarna's Automower numbering (aioautomower).
  GARDENA does not publish this list, so it is marked "probable".
- Lawn coverage layout is inferred from live data and the SILENO city manual.
"""

from __future__ import annotations

import base64
import copy
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, NamedTuple

LEMONBEAT = "lemonbeat/0"


class Status(NamedTuple):
    state: str  # the Status sensor's state key
    activity: str | None  # mowing | leaving | returning | docked | paused | error


# lemonbeat/0/status -> Status
GEN1_STATUS: dict[int, Status] = {
    0: Status("paused", "paused"),
    1: Status("mowing_schedule", "mowing"),
    2: Status("searching_station", "returning"),
    3: Status("charging", "docked"),
    4: Status("leaving_station", "leaving"),
    5: Status("waiting_software_update", "paused"),
    6: Status("waiting_power_up", "paused"),
    7: Status("parked_week_timer", "docked"),
    8: Status("parked_by_user", "docked"),
    9: Status("off_main_switch", "paused"),
    10: Status("waiting_stop_pressed", "paused"),
    11: Status("status_unknown", None),
    12: Status("error", "error"),
    13: Status("error_power_up", "error"),
    # The app calls 14 "Disabled. Manual start needed". Seen 2026-11-10 in the
    # station after park until further notice. It won't move until started, so
    # it's shown as an error (owner's choice).
    14: Status("waiting", "error"),
    15: Status("mowing_manual", "mowing"),
    16: Status("parked_auto_timer", "docked"),
    17: Status("parked_day_limit", "docked"),
    18: Status("parked_frost", "docked"),
}

# source_for_next_start, order from the schema description.
NEXT_START_SOURCE = {
    0: "none",
    1: "daily_limit",
    2: "week_timer",
    3: "countdown",
    4: "charging",
    5: "auto_timer",
    6: "frost",
}

# Probable meaning (Husqvarna Automower numbering, not published by GARDENA).
ERROR_CODES: dict[int, str] = {
    0: "no_error",
    1: "outside_working_area",
    2: "no_loop_signal",
    3: "wrong_loop_signal",
    4: "loop_sensor_front",
    5: "loop_sensor_rear",
    6: "loop_sensor_left",
    7: "loop_sensor_right",
    8: "wrong_pin_code",
    9: "trapped",
    10: "upside_down",
    11: "low_battery",
    12: "empty_battery",
    13: "no_drive",
    14: "mower_lifted",
    15: "lifted",
    16: "stuck_in_charging_station",
    17: "charging_station_blocked",
    18: "collision_sensor_rear",
    19: "collision_sensor_front",
    20: "wheel_motor_blocked_right",
    21: "wheel_motor_blocked_left",
    22: "wheel_drive_right",
    23: "wheel_drive_left",
    24: "cutting_system_blocked",
    25: "cutting_system_blocked",
    26: "invalid_device_combination",
    27: "settings_restored",
    28: "memory_circuit_problem",
    29: "slope_too_steep",
    30: "charging_system_problem",
    31: "stop_button_problem",
    32: "tilt_sensor_problem",
    33: "mower_tilted",
    34: "cutting_stopped_slope",
    35: "wheel_motor_overloaded_right",
    36: "wheel_motor_overloaded_left",
    37: "charging_current_too_high",
    38: "electronic_problem",
    39: "cutting_motor_problem",
    40: "limited_cutting_height_range",
    41: "unexpected_cutting_height_adjustment",
    42: "limited_cutting_height_range",
    43: "cutting_height_problem_drive",
    44: "cutting_height_problem_current",
    45: "cutting_height_problem_direction",
    46: "cutting_height_blocked",
    47: "cutting_height_problem",
    48: "no_response_from_charger",
    49: "ultrasonic_problem",
    50: "guide_1_not_found",
    51: "guide_2_not_found",
    52: "guide_3_not_found",
    53: "gps_navigation_problem",
    54: "weak_gps_signal",
    55: "difficult_finding_home",
    56: "guide_calibration_done",
    57: "guide_calibration_failed",
    58: "temporary_battery_problem",
    59: "temporary_battery_problem",
    60: "temporary_battery_problem",
    61: "temporary_battery_problem",
    62: "battery_restriction_temperature",
    63: "temporary_battery_problem",
    64: "temporary_battery_problem",
    65: "temporary_battery_problem",
    66: "battery_problem",
    67: "battery_problem",
    68: "temporary_battery_problem",
    69: "alarm_mower_switched_off",
    70: "alarm_mower_stopped",
    71: "alarm_mower_lifted",
    72: "alarm_mower_tilted",
    73: "alarm_mower_in_motion",
    74: "alarm_outside_geofence",
    75: "connection_changed",
    76: "connection_not_changed",
    77: "com_board_not_available",
    78: "slipped",
}
# Shown for a code that isn't in the table; the number is in the "code" attribute.
UNKNOWN_ERROR = "unknown_code"


def error_key(code: Any) -> str | None:
    """State key for an error code. None only when the mower reports no code."""
    if not isinstance(code, int):
        return None
    return ERROR_CODES.get(code, UNKNOWN_ERROR)


_VALUE_KEYS = ("vi", "vf", "vb", "vs", "vo", "ai", "as")
_LATLON_SCALE = 1e-7
_HEADING_SCALE = 0.1
# Far-future pause the official library writes for "park until further notice".
PARK_INDEFINITELY = (2042).to_bytes(2, "little") + bytes([12, 31, 22, 0])
INDEFINITE_YEAR = 2040
NO_PAUSE_BEFORE_YEAR = 2000


def field_value(field: Any) -> Any:
    """Return the typed value of a resource dict like {"ts": .., "vi": 5}."""
    if not isinstance(field, dict):
        return None
    for key in _VALUE_KEYS:
        if key in field:
            value = field[key]
            if key == "vo":
                if not value:
                    return b""
                try:
                    return base64.b64decode(value)
                except (ValueError, TypeError):
                    return None
            return value
    return None


def get_field(data: dict[str, Any], path: str) -> dict[str, Any] | None:
    node: Any = data
    for key in path.split("/"):
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node if isinstance(node, dict) else None


def get_value(data: dict[str, Any], path: str) -> Any:
    return field_value(get_field(data, path))


def lb_value(data: dict[str, Any], resource: str) -> Any:
    """Value of a lemonbeat/0 resource, e.g. lb_value(data, "status")."""
    return get_value(data, f"{LEMONBEAT}/{resource}")


def mower_status(data: dict[str, Any]) -> Status | None:
    return GEN1_STATUS.get(lb_value(data, "status"))


def local_naive_from_epoch(raw: bytes | None) -> datetime | None:
    """4-byte big-endian seconds since 1970 in the mower's local time. 0 = none."""
    if not raw or len(raw) != 4:
        return None
    seconds = int.from_bytes(raw, "big")
    if seconds == 0:
        return None
    return datetime.fromtimestamp(seconds, UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class PausedUntil:
    when: datetime | None  # naive local time
    indefinitely: bool


def decode_paused_until(raw: bytes | None) -> PausedUntil | None:
    """year (2 bytes LE), month, day, hour, minute.

    Observed on the real mower:
    - b2 07 01 01 00 00 (1970-01-01) after resuming in the app = no pause.
    - f8 07 0c 1f 16 00 (2040-12-31 22:00) = the app's "until further notice".
    - fa 07 ... (2042) = the official library's "until further notice".
    """
    if not raw or len(raw) < 6 or not any(raw):
        return None
    year = int.from_bytes(raw[0:2], "little")
    if year < NO_PAUSE_BEFORE_YEAR:
        return None
    if year >= INDEFINITE_YEAR:
        return PausedUntil(None, True)
    try:
        return PausedUntil(datetime(year, raw[2], raw[3], raw[4], raw[5]), False)
    except ValueError:
        return None


def mower_activity(data: dict[str, Any]) -> str | None:
    status = mower_status(data)
    return status.activity if status else None


_WEEKDAYS = [
    (0x02, "Mon"),
    (0x04, "Tue"),
    (0x08, "Wed"),
    (0x10, "Thu"),
    (0x20, "Fri"),
    (0x40, "Sat"),
    (0x01, "Sun"),
]


@dataclass(frozen=True)
class ScheduleEntry:
    schedule_id: int
    weekdays: list[str]
    start: str
    duration_minutes: int
    action: int

    def summary(self, names: Mapping[str, str] | None = None) -> str:
        """E.g. "Mon Tue 07:46, 8 h 9 min". names: "Mon" -> the text to show."""
        names = names or {}
        if self.weekdays:
            days = " ".join(names.get(day, day) for day in self.weekdays)
        else:
            days = names.get("no_days", "no days")
        hours, minutes = divmod(self.duration_minutes, 60)
        return f"{days} {self.start}, {hours} h {minutes} min"


def decode_schedule(raw: bytes | None) -> list[ScheduleEntry] | None:
    """7-byte entries: id, weekday mask, hour, minute, duration (2 bytes LE), action."""
    if raw is None or len(raw) % 7:
        return None
    entries = []
    for i in range(0, len(raw), 7):
        e = raw[i : i + 7]
        entries.append(
            ScheduleEntry(
                schedule_id=e[0],
                weekdays=[name for bit, name in _WEEKDAYS if e[1] & bit],
                start=f"{e[2]:02d}:{e[3]:02d}",
                duration_minutes=int.from_bytes(e[4:6], "little"),
                action=e[6],
            )
        )
    return entries


@dataclass(frozen=True)
class CoverageArea:
    """One "Lawn coverage" area (manual: Settings > Lawn coverage > Area 1-3).

    Inferred layout per 6 bytes: guide, distance m (2 bytes LE), share %,
    enabled, reserved.
    """

    area: int
    guide: int
    distance_m: int
    share_percent: int
    enabled: bool
    raw_hex: str


def decode_lawn_coverage(raw: bytes | None) -> list[CoverageArea] | None:
    if raw is None or not raw or len(raw) % 6:
        return None
    areas = []
    for n, i in enumerate(range(0, len(raw), 6), start=1):
        e = raw[i : i + 6]
        areas.append(
            CoverageArea(
                area=n,
                guide=e[0],
                distance_m=int.from_bytes(e[1:3], "little"),
                share_percent=e[3],
                enabled=bool(e[4]),
                raw_hex=e.hex(" "),
            )
        )
    return areas


# Start zones.
#
# Starting a zone in the GARDENA app sends the mower only a distance along the
# guide wire (verified: "Framsida" sent 45 m in mower_timer_with_distance).
# The app's LONA zones and their names live in the GARDENA cloud; the mower
# itself stores just three start areas ("Lawn coverage"). So a zone here is a
# name plus a distance:
# - zone N with a distance set in the options = the user's own zone, e.g. one
#   of the app's LONA zones;
# - otherwise zone 1-3 falls back to the mower's start area N.
# Zone 0 = automatic: distance 0, which GARDENA's library calls the "default
# starting point". Verified: the app's "According to starting points" sends
# exactly this (00 00 + seconds); the mower then picks a start point from its
# Lawn coverage shares.

ZONE_AUTO = 0
# The GARDENA app allows at most 4 zones, each with its own start point.
MAX_ZONES = 4


def zone_name_key(zone: int) -> str:
    return f"zone_{zone}_name"


def zone_distance_key(zone: int) -> str:
    return f"zone_{zone}_distance"


@dataclass(frozen=True)
class StartZone:
    number: int
    name: str | None
    distance_m: int | None  # None = not set yet; can't be started
    from_mower: bool


def start_zones(data: dict[str, Any], options: Mapping[str, Any]) -> list[StartZone]:
    """Zones 1-4 (the app's maximum), excluding Automatic, in number order.

    All four are always listed so the list matches the app; a zone without a
    distance (from the options or the mower's start area) has distance_m None.
    """
    areas = {
        area.area: area.distance_m
        for area in decode_lawn_coverage(lb_value(data, "starting_points")) or []
    }
    zones = []
    for number in range(1, MAX_ZONES + 1):
        name = options.get(zone_name_key(number)) or None
        custom = options.get(zone_distance_key(number))
        if isinstance(custom, (int, float)):
            zones.append(StartZone(number, name, int(custom), from_mower=False))
        elif number in areas:
            zones.append(StartZone(number, name, areas[number], from_mower=True))
        else:
            zones.append(StartZone(number, name, None, from_mower=False))
    return zones


def start_zone_distance(data: dict[str, Any], options: Mapping[str, Any], zone: int) -> int | None:
    """Metres along the guide wire for a zone number. None = no such zone or not set."""
    if zone == ZONE_AUTO:
        return 0
    for start_zone in start_zones(data, options):
        if start_zone.number == zone:
            return start_zone.distance_m
    return None


@dataclass(frozen=True)
class Position:
    latitude: float
    longitude: float
    heading: float | None
    lona_ready: bool
    gnss_latitude: float
    gnss_longitude: float
    gnss_accuracy: int
    compass_heading: float
    compass_calibrated: bool


def decode_position(raw: bytes | None) -> Position | None:
    """26-byte position payload, layout from the official library."""
    if not raw or len(raw) != 26:
        return None
    (glat, glon, gacc, lat, lon, heading, ready, compass, calibrated) = struct.unpack(
        ">2iI2ih?h?", raw
    )
    if lat == 0 and lon == 0:
        # No fix yet. Don't put the mower at 0, 0 on the map.
        return None
    return Position(
        latitude=lat * _LATLON_SCALE,
        longitude=lon * _LATLON_SCALE,
        heading=heading * _HEADING_SCALE if ready or calibrated else None,
        lona_ready=ready,
        gnss_latitude=glat * _LATLON_SCALE,
        gnss_longitude=glon * _LATLON_SCALE,
        gnss_accuracy=gacc,
        compass_heading=compass * _HEADING_SCALE,
        compass_calibrated=calibrated,
    )


def encode_start_mowing(seconds: int, meters_from_station: int = 0) -> bytes:
    """mower_timer_with_distance: distance m (2 bytes BE) + seconds (4 bytes BE).

    seconds = 0 means "park until next schedule" per the official library.
    """
    return meters_from_station.to_bytes(2, "big") + seconds.to_bytes(4, "big")


# Statuses during a timed start (app, Home Assistant, or the mower's buttons).
_TIMED_RUN_STATUSES = {4, 15}  # leaving_station, mowing_manual


def timed_run_end_ts(data: dict[str, Any]) -> int | None:
    """Unix seconds when the current timed start ends, or None.

    The start command (mower_timer_with_distance) holds the duration; its
    report timestamp is when it was sent.
    Only meaningful while the mower is on such a run.
    """
    if lb_value(data, "status") not in _TIMED_RUN_STATUSES:
        return None
    field = get_field(data, f"{LEMONBEAT}/mower_timer_with_distance")
    raw = field_value(field)
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 6:
        return None
    seconds = int.from_bytes(raw[2:6], "big")
    ts = field.get("ts")
    if seconds <= 0 or not isinstance(ts, int):
        return None
    return ts + seconds


@dataclass(frozen=True)
class StartCommand:
    distance_m: int
    seconds: int


def decode_start_command(raw: bytes | None) -> StartCommand | None:
    """mower_timer_with_distance as last written by the app or Home Assistant.

    Seen: 00 00 00 00 0e 10 = automatic, 1 h; 00 03 00 00 0e 10 = 3 m, 1 h;
    all zeros after a park.
    """
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 6:
        return None
    return StartCommand(int.from_bytes(raw[0:2], "big"), int.from_bytes(raw[2:6], "big"))


def decode_version_bytes(raw: bytes | None) -> str | None:
    """LONA firmware versions: 02 0b 00 00 ... = 2.11.0. All zeros = none."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 3 or not any(raw):
        return None
    return ".".join(str(b) for b in raw[:3])


def opaque_payload(raw: bytes) -> dict[str, str]:
    return {"vo": base64.b64encode(raw).decode("ascii")}


def hexdump(raw: Any) -> str | None:
    return raw.hex(" ") if isinstance(raw, (bytes, bytearray)) else None


# Resources that change every few seconds while mowing; they don't count as
# "contact" so the Last contact sensor doesn't write history every 3 seconds.
_CHATTY = {"position", "position_timer", "_urn"}


def last_contact_ts(data: dict[str, Any]) -> int | None:
    """Newest report timestamp (Unix seconds) across the mower's resources."""
    newest = None
    for obj in data.values():
        if not isinstance(obj, dict):
            continue
        for instance in obj.values():
            if not isinstance(instance, dict):
                continue
            for name, field in instance.items():
                if name in _CHATTY or not isinstance(field, dict):
                    continue
                ts = field.get("ts")
                if isinstance(ts, int) and (newest is None or ts > newest):
                    newest = ts
    return newest


def offline_copy(device: dict[str, Any]) -> dict[str, Any]:
    """A copy of a device ({"service", "data"}) that reports the mower as offline."""
    result = copy.deepcopy(device)
    status = result["data"].setdefault("connection_status", {}).setdefault("0", {})
    status["online"] = {**(status.get("online") or {}), "vb": False}
    return result


def _is_gen1_mower(data: dict[str, Any]) -> bool:
    return get_field(data, f"{LEMONBEAT}/status") is not None and (
        get_value(data, "device/0/device_type") == "Robotics Lawnmower"
    )


def is_mower(data: dict[str, Any]) -> bool:
    """The supported mower: a gen-1 SILENO with LONA, i.e. city/life 53988.

    Told apart by LONA rather than the model number text, because LONA is what
    the integration needs (start distance, position, zones).
    """
    return _is_gen1_mower(data) and get_field(data, f"{LEMONBEAT}/lona_control") is not None


def is_unsupported_mower(data: dict[str, Any]) -> bool:
    """Another gen-1 SILENO (no LONA): found, but not supported."""
    return _is_gen1_mower(data) and not is_mower(data)
