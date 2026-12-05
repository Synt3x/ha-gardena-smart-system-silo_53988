"""Setup, reconnect, entities and commands."""

from __future__ import annotations

import base64
import copy
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.gardena_sileno_local import api, switch
from custom_components.gardena_sileno_local.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .const import MOWER_ID, vo
from .test_winter import BATTERY, MOWER, settle, setup, states, tried_again


async def call(hass, domain, service, **data):
    await hass.services.async_call(domain, service, {"entity_id": MOWER, **data}, blocking=True)


def sent(gateway):
    path, payload = gateway.writes[-1]
    return path.rsplit("/", 1)[1], base64.b64decode(payload["vo"]).hex()


async def test_gateway_down_retries(hass, gateway, entry):
    gateway.up = False
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_wrong_password_asks_again(hass, gateway, entry):
    gateway.password = "00000000"
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [f["context"]["source"] for f in hass.config_entries.flow.async_progress()] == ["reauth"]


async def test_gateway_without_mower_retries(hass, gateway, entry):
    """After a power cut the gateway answers before it knows the mower."""
    gateway.mowers = {}
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_other_model_is_refused(hass, gateway, entry):
    """Another gen-1 SILENO (no LONA) gets no entities and a clear reason."""
    gateway.without_lona()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "53988" in entry.reason
    assert not hass.states.async_all()


async def test_reconnects(hass, gateway, entry):
    await setup(hass, entry)
    gateway.go_down()
    await settle(hass, tried_again(gateway))
    assert states(hass, MOWER, BATTERY) == [STATE_UNAVAILABLE] * 2
    gateway.up = True
    await settle(hass, lambda: hass.states.get(MOWER).state == "docked")
    assert states(hass, MOWER, BATTERY) == ["docked", "77"]


async def test_commands(hass, gateway, entry):
    await setup(hass, entry)
    await call(hass, "lawn_mower", "start_mowing")
    assert sent(gateway) == ("mower_timer_with_distance", "000000002a30")  # automatic, 180 min
    await call(hass, "gardena_sileno_local", "start_mowing_for", duration=60, zone=2)
    assert sent(gateway) == ("mower_timer_with_distance", "002d00000e10")  # 45 m, as the app
    await call(hass, "gardena_sileno_local", "start_mowing_for", duration=60, distance=3)
    assert sent(gateway) == ("mower_timer_with_distance", "000300000e10")
    await call(hass, "lawn_mower", "dock")
    assert sent(gateway) == ("mower_timer_with_distance", "000000000000")
    hass.config_entries.async_update_entry(entry, options={"dock_mode": "further_notice"})
    await call(hass, "lawn_mower", "dock")
    assert sent(gateway) == ("action_paused_until_1", "fa070c1f1600")


async def test_zone_without_distance(hass, gateway, entry):
    await setup(hass, entry)
    with pytest.raises(ServiceValidationError):
        await call(hass, "gardena_sileno_local", "start_mowing_for", duration=60, zone=4)
    assert not gateway.writes


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (api.CannotConnect("down"), "gateway_unreachable"),
        (api.CommandFailed("bad"), "command_rejected"),
    ],
)
async def test_command_errors_are_explained(hass, gateway, entry, monkeypatch, error, key):
    await setup(hass, entry)

    async def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(gateway.client, "write", fail)
    with pytest.raises(HomeAssistantError) as caught:
        await call(hass, "lawn_mower", "start_mowing")
    assert caught.value.translation_key == key


async def test_continuous_position_arms_when_leaving(hass, gateway, entry):
    await setup(hass, entry)
    assert not gateway.writes
    gateway.set_status(4)
    await hass.async_block_till_done()
    assert gateway.writes == [("lemonbeat/0/position_timer", {"vi": 3600})]


async def test_diagnostics_hide_personal_data(hass, gateway, entry):
    await setup(hass, entry)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("192.0.2.10", "1a2b3c4d", "12345678", "0123456789abcdef"):
        assert secret not in text


async def test_start_zones_with_the_same_label(hass, gateway, entry):
    """Two zones named alike stay apart: the zone is stored by number, not label."""
    hass.config_entries.async_update_entry(
        entry, options={"zone_1_name": "Front", "zone_1_distance": 45, "zone_2_name": "Front"}
    )
    await setup(hass, entry)
    select = "select.gardena_sileno_start_zone"
    assert hass.states.get(select).attributes["options"] == [
        "Automatic",
        "Front (45 m)",
        "Front (Zone 2, 45 m)",
        "Zone 3 (0 m)",
        "Zone 4 (not set)",
    ]
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": select, "option": "Front (Zone 2, 45 m)"},
        blocking=True,
    )
    assert hass.states.get(select).attributes["zone"] == 2
    await call(hass, "lawn_mower", "start_mowing")
    assert sent(gateway) == ("mower_timer_with_distance", "002d00002a30")  # 45 m, 180 min


async def test_continuous_position_waits_for_the_gateway(hass, gateway, entry, monkeypatch, caplog):
    """No write attempts (and no log line every 5 minutes) while the gateway is down."""
    monkeypatch.setattr(switch, "REARM_AFTER", 0)
    await setup(hass, entry)
    gateway.set_status(1)  # mowing
    await hass.async_block_till_done()
    gateway.go_down()
    await settle(hass, tried_again(gateway))
    gateway.writes.clear()
    caplog.clear()
    for tick in range(1, 4):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5 * tick + 1))
        await hass.async_block_till_done()
    assert "Could not turn on position reporting" not in caplog.text

    gateway.up = True
    await settle(hass, lambda: hass.states.get(MOWER).state == "mowing")
    assert gateway.writes[-1] == ("lemonbeat/0/position_timer", {"vi": 3600})


async def test_only_the_entrys_own_mower(hass, gateway, entry):
    """Another mower on the same gateway gets no entities in this entry."""
    gateway.mowers["fedcba9876543210"] = copy.deepcopy(gateway.mowers[MOWER_ID])
    await setup(hass, entry)
    assert [s.entity_id for s in hass.states.async_all("lawn_mower")] == [MOWER]


async def test_texts_follow_the_language(hass, gateway, entry):
    """Start zone labels and schedule weekdays come from the translation files."""
    schedule = bytes([1, 0x7E, 7, 46, 0xE9, 0x01, 0])  # Mon-Sat 07:46 for 8 h 9 min
    gateway.mowers[MOWER_ID]["lemonbeat"]["0"]["schedule_config"] = vo(schedule)
    await setup(hass, entry)
    registry = er.async_get(hass)

    def state(platform, key):
        entity_id = registry.async_get_entity_id(
            platform, "gardena_sileno_local", f"{MOWER_ID}_{key}"
        )
        return hass.states.get(entity_id)

    assert state("select", "start_zone").attributes["options"] == [
        "Automatic",
        "Zone 1 (3 m)",
        "Zone 2 (45 m)",
        "Zone 3 (0 m)",
        "Zone 4 (not set)",
    ]
    assert state("sensor", "schedule").state == "Mon Tue Wed Thu Fri Sat 07:46, 8 h 9 min"


async def test_upgrade_removes_entities_dropped_in_0_4_0(hass, gateway, entry):
    """The owner upgrades from 0.3.1, so this runs on the real install."""
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor", "gardena_sileno_local", f"{MOWER_ID}_start_delay", config_entry=entry
    )
    await setup(hass, entry)
    assert registry.async_get(old.entity_id) is None
    assert registry.async_get_entity_id("lawn_mower", "gardena_sileno_local", f"{MOWER_ID}_mower")


async def test_password_changed_while_away_asks_again(hass, gateway, entry):
    await setup(hass, entry)
    gateway.go_down()
    await settle(hass, tried_again(gateway))
    gateway.password, gateway.up = "00000000", True
    await settle(hass, lambda: hass.config_entries.flow.async_progress())
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_mowing_ends_and_schedule_paused(hass, gateway, entry):
    sent_at = int(dt_util.utcnow().timestamp()) - 60
    mower = gateway.mowers[MOWER_ID]["lemonbeat"]["0"]
    mower["status"] = {"ts": sent_at, "vi": 15}  # mowing (manual)
    mower["mower_timer_with_distance"] = {
        "ts": sent_at,
        "vo": base64.b64encode(bytes.fromhex("002d00000e10")).decode(),  # 45 m, 1 h
    }
    mower["action_paused_until_1"] = vo(bytes.fromhex("f8070c1f1600"))  # until further notice
    await setup(hass, entry)
    ends = dt_util.parse_datetime(hass.states.get("sensor.gardena_sileno_mowing_ends").state)
    assert ends == dt_util.utc_from_timestamp(sent_at + 3600)
    assert hass.states.get("binary_sensor.gardena_sileno_schedule_paused").state == "on"
    gateway.set_status(3)  # charging: the run is over
    await hass.async_block_till_done()
    assert hass.states.get("sensor.gardena_sileno_mowing_ends").state == "unknown"


async def test_continuous_position_off_sends_nothing(hass, gateway, entry):
    await setup(hass, entry)
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.gardena_sileno_continuous_position_reporting"},
        blocking=True,
    )
    gateway.set_status(4)  # leaving the station
    await hass.async_block_till_done()
    assert not gateway.writes


async def test_entity_defaults(hass, gateway, entry):
    """Position is on the dashboard; duplicates and static versions are off by default."""
    await setup(hass, entry)
    registry = er.async_get(hass)

    def reg(platform, key):
        entity_id = registry.async_get_entity_id(
            platform, "gardena_sileno_local", f"{MOWER_ID}_{key}"
        )
        return registry.async_get(entity_id)

    assert reg("device_tracker", "position").entity_category is None
    assert reg("device_tracker", "position").disabled_by is None
    for key in ("latitude", "longitude", "mainboard_version", "mmi_version", "lona_boot_version"):
        assert reg("sensor", key).disabled_by is er.RegistryEntryDisabler.INTEGRATION, key
    for key in ("software_version", "lona_version"):
        assert reg("sensor", key).disabled_by is None, key


async def test_charging(hass, gateway, entry):
    await setup(hass, entry)
    charging = "binary_sensor.gardena_sileno_charging"
    assert hass.states.get(charging).state == "off"  # parked by user
    gateway.set_status(3)
    await hass.async_block_till_done()
    assert hass.states.get(charging).state == "on"
    gateway.set_online(False)
    await hass.async_block_till_done()
    assert hass.states.get(charging).state == STATE_UNAVAILABLE


async def test_diagnostics_are_readable(hass, gateway, entry):
    await setup(hass, entry)
    report = await async_get_config_entry_diagnostics(hass, entry)
    assert report["integration_version"]
    assert report["decoded"]["status"] == "parked_by_user"
    assert report["decoded"]["last_error"] == "trapped"
    assert report["decoded"]["battery"] == 77
    assert report["mower"]["device"]["0"]["serial_number"] == "**REDACTED**"
