"""Home Assistant tests: config flow, entities, push and reconnection."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tefal_reveil_cafe.const import DOMAIN
from custom_components.tefal_reveil_cafe.protocol import SERVICE_UUID

from .conftest import ADDRESS

BASE = "custom_components.tefal_reveil_cafe"


@pytest.fixture(autouse=True)
def _bluetooth(hass, enable_bluetooth, device):
    with (
        patch(f"{BASE}.config_flow.async_ble_device_from_address", return_value=device),
        patch(
            f"{BASE}.coordinator.bluetooth.async_ble_device_from_address",
            return_value=device,
        ) as lookup,
    ):
        yield lookup


@pytest.fixture
async def entry(hass, machine):
    item = MockConfigEntry(
        domain=DOMAIN,
        title="Réveil Café",
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
    )
    item.add_to_hass(hass)
    await hass.config_entries.async_setup(item.entry_id)
    await hass.async_block_till_done()
    yield item
    if item.state is ConfigEntryState.LOADED:
        await hass.config_entries.async_unload(item.entry_id)


def entity(hass, platform, key):
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{ADDRESS}_{key}"
    )
    assert entity_id
    return entity_id


def value(hass, platform, key):
    return hass.states.get(entity(hass, platform, key)).state


async def test_entities_and_switch(hass, machine, entry) -> None:
    assert entry.state is ConfigEntryState.LOADED
    assert value(hass, "switch", "coffee") == "off"
    assert value(hass, "sensor", "phase") == "standby"
    assert value(hass, "sensor", "total_cycles") == "321"
    assert value(hass, "sensor", "next_program") == "unknown"
    assert value(hass, "binary_sensor", "descaling") == "on"
    clocks = [frame for frame in machine.written if frame[2] == 4]
    assert len(clocks) == 1 and machine.clock[0] < 7
    target = {"entity_id": entity(hass, "switch", "coffee")}
    await hass.services.async_call("switch", "turn_on", target, blocking=True)
    assert value(hass, "switch", "coffee") == "on"
    assert value(hass, "sensor", "phase") == "brewing"
    assert float(value(hass, "sensor", "auto_off")) == 40
    await hass.services.async_call("switch", "turn_off", target, blocking=True)
    assert value(hass, "switch", "coffee") == "off"


async def test_programs_attribute(hass, machine, entry) -> None:
    sensor = entity(hass, "sensor", "next_program")
    assert hass.states.get(sensor).attributes["programs"] == []
    machine.programs[0] = bytes([0xFF, 0xFF, 7, 15]) + bytes([0xFF] * 10)
    machine.programs[1] = bytes([6 | 0x20, 45]) + bytes([0xFF] * 12)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(sensor).attributes["programs"] == [
        {"weekday": 0, "time": "06:45", "one_shot": True},
        {"weekday": 1, "time": "07:15", "one_shot": False},
    ]
    assert value(hass, "sensor", "next_program") != "unknown"


async def test_buttons(hass, machine, entry) -> None:
    for key in ("reset_descaling", "sync_clock"):
        await hass.services.async_call(
            "button", "press", {"entity_id": entity(hass, "button", key)}, blocking=True
        )
    assert value(hass, "binary_sensor", "descaling") == "off"
    assert any(frame[2] == 4 for frame in machine.written)


async def test_push(hass, machine, entry) -> None:
    machine.auto_off = 2400
    machine.clients[-1].push(machine.state())
    await hass.async_block_till_done()
    assert value(hass, "switch", "coffee") == "on"


async def test_reconnects_then_unavailable(hass, machine, entry, _bluetooth) -> None:
    machine.clients[-1].drop()
    await hass.async_block_till_done(wait_background_tasks=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(machine.clients) == 2
    assert value(hass, "switch", "coffee") == "off"
    _bluetooth.return_value = None
    machine.clients[-1].drop()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=200))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, "switch", "coffee") == "unavailable"
    starts = [frame for frame in machine.written if frame[2] == 2]
    assert starts == []


async def test_refused_command(hass, machine, entry) -> None:
    machine.nack = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch",
            "turn_on",
            {"entity_id": entity(hass, "switch", "coffee")},
            blocking=True,
        )
    assert value(hass, "switch", "coffee") == "off"


async def test_setup_retry_and_unload(hass, machine, entry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not machine.clients[-1].is_connected
    machine.silent = True
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not machine.clients[-1].is_connected


async def test_flow_bluetooth_retry_then_success(hass, machine) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_BLUETOOTH},
        data=SimpleNamespace(address=ADDRESS, name="FCM", service_uuids=[SERVICE_UUID]),
    )
    assert result["step_id"] == "pair"
    machine.refuse_access = True
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "cannot_connect"}
    machine.refuse_access = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_flow_user(hass, machine) -> None:
    infos = [
        SimpleNamespace(address=ADDRESS, name="FCM", service_uuids=[SERVICE_UUID]),
        SimpleNamespace(address="11:22:33:44:55:66", name="autre", service_uuids=[]),
        SimpleNamespace(
            address="AA:BB:CC:00:11:22", name="CoffeeConnect", service_uuids=[]
        ),
    ]
    with patch(f"{BASE}.config_flow.async_discovered_service_info", return_value=infos):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        assert result["step_id"] == "user"
        options = result["data_schema"].schema["address"].container
        assert set(options) == {ADDRESS, "AA:BB:CC:00:11:22"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["step_id"] == "pair"
    with patch(f"{BASE}.config_flow.async_discovered_service_info", return_value=[]):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert result["reason"] == "no_devices_found"


async def test_stop_when_auto_off_came_first(hass, machine, entry) -> None:
    target = {"entity_id": entity(hass, "switch", "coffee")}
    await hass.services.async_call("switch", "turn_on", target, blocking=True)
    machine.auto_off = 0  # Stopped by itself, Home Assistant not told yet.
    await hass.services.async_call("switch", "turn_off", target, blocking=True)
    assert value(hass, "switch", "coffee") == "off"
    stops = [frame for frame in machine.written if frame[2] == 3]
    assert len(stops) == 1
    await hass.services.async_call("switch", "turn_off", target, blocking=True)
    stops = [frame for frame in machine.written if frame[2] == 3]
    assert len(stops) == 1
