"""Tests for setup, polling and entities."""
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import ASSET, DEVICES, DEVICES_URL, device, ok

TEMPERATURE = "sensor.ls3_a_temperature"
LEAK = "binary_sensor.sw2_b_water_leak"
HUB_ONLINE = "binary_sensor.h6_pro_hub_online"


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def poll(hass, aioclient_mock, **response):
    """Let the next poll get this response."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(DEVICES_URL, **response)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_states(hass, entry, aioclient_mock):
    aioclient_mock.get(DEVICES_URL, json=ok(DEVICES))
    await setup(hass, entry)
    assert float(hass.states.get(TEMPERATURE).state) == 22.5
    assert float(hass.states.get("sensor.ls3_a_humidity").state) == 50.0
    assert hass.states.get("sensor.ls3_a_battery").state == "98"
    assert hass.states.get(LEAK).state == "off"
    hub = hass.states.get(HUB_ONLINE)
    assert hub.state == "on"
    assert hub.attributes["icon"] == "mdi:router-wireless"
    assert aioclient_mock.mock_calls[0][3]["X-API-Key"] == "mok_old_x"
    assert entry.unique_id == ASSET


@pytest.mark.parametrize(
    "response", [{"exc": TimeoutError()}, {"status": 500}, {"json": {"success": False}}]
)
async def test_outage_is_unavailable_not_dry(hass, entry, aioclient_mock, response):
    aioclient_mock.get(DEVICES_URL, json=ok(DEVICES))
    await setup(hass, entry)
    await poll(hass, aioclient_mock, **response)
    for entity_id in (TEMPERATURE, LEAK, HUB_ONLINE):
        assert hass.states.get(entity_id).state == "unavailable"
    await poll(hass, aioclient_mock, json=ok(DEVICES))
    assert hass.states.get(LEAK).state == "off"


async def test_leak_is_reported(hass, entry, aioclient_mock):
    aioclient_mock.get(DEVICES_URL, json=ok([device("b", "SW2", {"water_leak": 1})]))
    await setup(hass, entry)
    assert hass.states.get(LEAK).state == "on"
    await poll(hass, aioclient_mock, json=ok([device("b", "SW2", {"water_leak": None})]))
    assert hass.states.get(LEAK).state == "unknown"


async def test_api_down_at_start_is_retried(hass, entry, aioclient_mock):
    aioclient_mock.get(DEVICES_URL, exc=TimeoutError())
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    await poll(hass, aioclient_mock, json=ok(DEVICES))
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(LEAK).state == "off"


async def test_removed_and_new_devices(hass, entry, aioclient_mock):
    aioclient_mock.get(DEVICES_URL, json=ok(DEVICES[:1]))
    await setup(hass, entry)
    assert hass.states.get(LEAK) is None
    await poll(hass, aioclient_mock, json=ok(DEVICES[1:]))
    assert hass.states.get(LEAK).state == "off"
    assert hass.states.get(TEMPERATURE).state == "unavailable"


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("at_start", [True, False])
async def test_rejected_key_asks_to_log_in(hass, entry, aioclient_mock, status, at_start):
    if at_start:
        aioclient_mock.get(DEVICES_URL, status=status)
        await setup(hass, entry)
    else:
        aioclient_mock.get(DEVICES_URL, json=ok(DEVICES))
        await setup(hass, entry)
        await poll(hass, aioclient_mock, status=status)
    flows = hass.config_entries.flow.async_progress()
    assert [flow["step_id"] for flow in flows] == ["reauth_confirm"]


async def test_unload(hass, entry, aioclient_mock):
    aioclient_mock.get(DEVICES_URL, json=ok(DEVICES))
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
