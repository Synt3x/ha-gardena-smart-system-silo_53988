"""GARDENA SILENO (gen 1) via the smart Gateway's local WebSocket API."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    DEFAULT_PORT,
    SERVICE,
    CannotConnect,
    GardenaLocalClient,
    GardenaLocalError,
    InvalidAuth,
)
from .const import DOMAIN
from .decode import (
    ZONE_AUTO,
    get_value,
    is_mower,
    is_unsupported_mower,
    mower_activity,
    offline_copy,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.LAWN_MOWER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
]

# Entities removed in 0.4.0 (always 0 or constant, or replaced by the
# Continuous position reporting switch). Their registry entries are deleted.
REMOVED_ENTITY_KEYS = (
    "manual_operation",
    "supported_starting_points",
    "supported_wires",
    "start_delay",
    "start_position_reporting",
)

RECONNECT_DELAY = 5
MAX_RECONNECT_DELAY = 300
# The gateway pushes every change. The periodic full read is only a safety net.
SAFETY_REFRESH = timedelta(minutes=15)
WINTER_STORAGE_VERSION = 1


def _winter_store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, dict[str, Any]]]:
    return Store(hass, WINTER_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.winter")


def _online(data: dict[str, Any]) -> bool | None:
    return get_value(data, "connection_status/0/online")


class GardenaCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    """The mower's state, updated by pushed events.

    One config entry is one mower: entry.unique_id is its device ID. data is
    the mower's objects as the gateway reports them, or None while unknown.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: GardenaLocalClient) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SAFETY_REFRESH
        )
        self.client = client
        # Set since 0.1.0: the config flow identifies the entry by the mower.
        assert entry.unique_id is not None
        self.mower_id: str = entry.unique_id
        self.start_zone = ZONE_AUTO
        # Winter mode: the mower's device ({"service", "data"}) as it was when
        # turned on, or None. Saved, so the entities can be set up while the
        # gateway is unplugged.
        self.winter: dict[str, Any] | None = None
        self.started_offline = False
        # Texts built in code (start zone labels, schedule weekdays), in Home
        # Assistant's language: "select.start_zone.state.automatic" -> "Automatic".
        self.texts: dict[str, str] = {}
        self._winter_store = _winter_store(hass, entry)
        # Whether the mower was out at the last update; None = not seen yet.
        self._was_out: bool | None = None

    async def async_load_texts(self) -> None:
        prefix = f"component.{DOMAIN}.entity."
        flat = await async_get_translations(
            self.hass, self.hass.config.language, "entity", {DOMAIN}
        )
        self.texts = {k.removeprefix(prefix): v for k, v in flat.items() if k.startswith(prefix)}

    async def async_load_winter(self) -> None:
        # On disk: {device id: device}, the format since 0.5.0.
        self.winter = (await self._winter_store.async_load() or {}).get(self.mower_id)

    async def _async_save_winter(self) -> None:
        await self._winter_store.async_save({self.mower_id: self.winter} if self.winter else {})

    async def async_set_winter(self, on: bool) -> None:
        self._was_out = None
        self.winter = offline_copy({"service": SERVICE, "data": self.data or {}}) if on else None
        if self.client.connected:
            self.async_devices_changed()
        else:
            self.async_gateway_lost()
        await self._async_save_winter()

    def _mower(self, reachable: bool) -> dict[str, Any] | None:
        """The mower's state: the gateway's, or the saved one in winter mode."""
        device = self.client.devices.get(self.mower_id)
        if device is None or not is_mower(device["data"]):
            device = self.winter
        elif self.winter is not None and not reachable:
            device = offline_copy(device)
        return device["data"] if device else None

    def _stored(self, data: dict[str, Any] | None) -> bool:
        """In winter mode and offline, so no contact is expected."""
        return self.winter is not None and data is not None and _online(data) is False

    @property
    def no_contact_expected(self) -> bool:
        return self._stored(self._mower(reachable=False))

    @callback
    def async_devices_changed(self) -> None:
        """New state from the gateway."""
        self._end_winter_if_started()
        self.async_set_updated_data(self._mower(reachable=True))

    @callback
    def async_gateway_lost(self) -> None:
        """The gateway can't be reached. That's fine if the mower is in winter mode."""
        data = self._mower(reachable=False)
        if self._stored(data):
            self.async_set_updated_data(data)
            return
        if data is not None:
            self.data = data
        # async_set_update_error only notifies on the first failure.
        already_failed = not self.last_update_success
        self.async_set_update_error(CannotConnect("Connection to gateway lost"))
        if already_failed:
            self.async_update_listeners()

    @callback
    def _end_winter_if_started(self) -> None:
        """A mower that drives out is not in storage, so a forgotten winter mode ends.

        Otherwise it would hide a mower that goes missing in summer.
        """
        device = self.client.devices.get(self.mower_id)
        if self.winter is None or device is None or not is_mower(device["data"]):
            return
        data = device["data"]
        if _online(data) is False:
            return
        out = mower_activity(data) in ("mowing", "leaving")
        was_out, self._was_out = self._was_out, out
        # Only a new departure: turning winter mode on during the last run
        # of the season must not turn it straight off again.
        if out and was_out is False:
            _LOGGER.info("The mower started, so winter mode was turned off")
            self.winter = None
            self._was_out = None
            self.hass.async_create_task(self._async_save_winter())

    async def _async_update_data(self) -> dict[str, Any] | None:
        """Read the full state again."""
        try:
            await self.client.discover()
        except GardenaLocalError as err:
            # With the connection up, the gateway's last word on the mower still counts.
            data = self._mower(reachable=self.client.connected)
            if self._stored(data):
                return data
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return self._mower(reachable=True)


type GardenaConfigEntry = ConfigEntry[GardenaCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: GardenaConfigEntry) -> bool:
    client = GardenaLocalClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PASSWORD],
        entry.data.get(CONF_PORT, DEFAULT_PORT),
    )
    coordinator = GardenaCoordinator(hass, entry, client)
    await coordinator.async_load_texts()
    await coordinator.async_load_winter()
    try:
        await client.connect()
        await client.discover()
    except InvalidAuth as err:
        await client.shutdown()
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="wrong_password"
        ) from err
    except GardenaLocalError as err:
        if not coordinator.winter:
            await client.shutdown()
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="setup_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        _LOGGER.info("Winter mode: starting without the gateway (%s)", err)
        coordinator.started_offline = True
        # Marks the connection as closed, so _keep_connected starts retrying.
        await client.close()
        coordinator.async_gateway_lost()
    else:
        coordinator.async_devices_changed()
    if coordinator.data is None:
        await client.shutdown()
        # Retry rather than fail for good, in case it's the supported mower
        # still reporting half its state after a power cut.
        reported = client.devices.get(coordinator.mower_id)
        if reported is not None and is_unsupported_mower(reported["data"]):
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN, translation_key="unsupported_model"
            )
        # Right after a power cut the gateway answers before it knows the mower.
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="no_mower_yet")
    entry.async_on_unload(client.add_listener(coordinator.async_devices_changed))
    entry.runtime_data = coordinator
    _remove_old_entities(hass, entry)
    entry.async_create_background_task(hass, _keep_connected(coordinator), f"{DOMAIN}_connection")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Options are read when used. Changing them only redraws entities (zone
    # names), so the connection is kept.
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


def _remove_old_entities(hass: HomeAssistant, entry: GardenaConfigEntry) -> None:
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id.endswith(tuple(f"_{key}" for key in REMOVED_ENTITY_KEYS)):
            registry.async_remove(entity.entity_id)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await _winter_store(hass, entry).async_remove()


async def _async_options_updated(hass: HomeAssistant, entry: GardenaConfigEntry) -> None:
    entry.runtime_data.async_update_listeners()


async def _keep_connected(coordinator: GardenaCoordinator) -> None:
    """Reconnect with backoff whenever the WebSocket drops."""
    client = coordinator.client
    while not client.stopped:
        await client.wait_closed()
        if client.stopped:
            return
        _LOGGER.log(
            logging.DEBUG if coordinator.no_contact_expected else logging.WARNING,
            "Lost connection to the GARDENA gateway, reconnecting",
        )
        coordinator.async_gateway_lost()
        delay = RECONNECT_DELAY
        while not client.stopped:
            await asyncio.sleep(delay)
            try:
                await client.connect()
                await client.discover()
            except InvalidAuth:
                _LOGGER.error("The gateway rejected the password")
                await client.shutdown()
                coordinator.config_entry.async_start_reauth(coordinator.hass)
                return
            except GardenaLocalError as err:
                _LOGGER.debug("Reconnect failed: %s", err)
                await client.close()
                delay = min(delay * 2, MAX_RECONNECT_DELAY)
            else:
                _LOGGER.info("Reconnected to the GARDENA gateway")
                if coordinator.started_offline:
                    # Set up from the saved state: start over with the real one.
                    coordinator.hass.config_entries.async_schedule_reload(
                        coordinator.config_entry.entry_id
                    )
                    return
                break


async def async_unload_entry(hass: HomeAssistant, entry: GardenaConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.client.shutdown()
    return unloaded
