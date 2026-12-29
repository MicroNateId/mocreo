"""Shared fixtures: a real Home Assistant core, with the MOCREO API mocked."""
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mocreo.api import BASE_URL

ASSET = "asset1"
DEVICES_URL = f"{BASE_URL}/assets/{ASSET}/devices"
KEYS_URL = f"{BASE_URL}/assets/{ASSET}/apikeys"


def ok(result):
    """Wrap a result the way the API does."""
    return {"success": True, "result": result, "messages": [], "errors": []}


def device(device_id, model, properties, device_type="NODE", online=True):
    """Build a device as the API returns it."""
    return {
        "id": device_id,
        "type": device_type,
        "model": model,
        "name": model,
        "attributes": {"labels": {"displayName": f"{model} {device_id}"}, "online": online},
        "properties": properties,
    }


DEVICES = [
    device("a", "LS3", {"temperature": 2250, "humidity": 5000, "battery_percentage": 98}),
    device("b", "SW2", {"water_leak": 0, "battery_percentage": 80}),
    device("hub", "H6-PRO", {}, "HUB"),
]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Load the integration from custom_components."""


@pytest.fixture
def entry(hass):
    """Add an entry as versions before 2.1 created it, without a unique ID."""
    entry = MockConfigEntry(
        domain="mocreo", title="Mocreo: Home", data={"api_key": "mok_old_x", "asset_id": ASSET}
    )
    entry.add_to_hass(hass)
    return entry
