"""Diagnostics: raw gateway state, for decoding unknown fields."""

from __future__ import annotations

import base64
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from . import GardenaConfigEntry
from .const import DOMAIN
from .decode import error_key, get_value, last_contact_ts, lb_value, mower_status

# Only the mower's own state is included, without its device ID or the
# gateway's other devices. The position is the owner's home location.
TO_REDACT = {CONF_PASSWORD, CONF_HOST, "serial_number", "position", "local_bd_address"}


def _with_hex(node: Any) -> Any:
    """Add a readable "hex" next to every base64 "vo" value.

    Runs after redaction, so redacted fields (already plain strings) are skipped.
    """
    if not isinstance(node, dict):
        return node
    result = {key: _with_hex(value) for key, value in node.items()}
    raw = node.get("vo")
    if isinstance(raw, str):
        try:
            result["hex"] = base64.b64decode(raw).hex(" ")
        except ValueError:
            pass
    return result


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GardenaConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    data = coordinator.data or {}
    status = mower_status(data)
    contact = last_contact_ts(data)
    return {
        "integration_version": str((await async_get_integration(hass, DOMAIN)).version),
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "connected": coordinator.client.connected,
        "last_update_success": coordinator.last_update_success,
        "started_offline": coordinator.started_offline,
        "winter_mode": coordinator.winter is not None,
        "start_zone": coordinator.start_zone,
        # The raw values below, read the way the entities read them, so a report
        # can be understood without decoding hex.
        "decoded": {
            "online": get_value(data, "connection_status/0/online"),
            "status_code": lb_value(data, "status"),
            "status": status.state if status else None,
            "activity": status.activity if status else None,
            "last_error_code": lb_value(data, "last_error_code"),
            "last_error": error_key(lb_value(data, "last_error_code")),
            "battery": lb_value(data, "battery_level"),
            "last_contact": dt_util.utc_from_timestamp(contact).isoformat() if contact else None,
            "firmware": get_value(data, "device/0/firmware_version"),
            "software": get_value(data, "device/0/software_version"),
        },
        "mower": _with_hex(async_redact_data(data, TO_REDACT)),
    }
