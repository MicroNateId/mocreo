"""Tests for setup and re-login."""
import pytest
from homeassistant.components.persistent_notification import (
    _async_get_or_create_notifications as async_get_notifications,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.mocreo.api import BASE_URL

from .conftest import ASSET, DEVICES, DEVICES_URL, KEYS_URL, ok

LOGIN = {"email": "user@example.com", "password": "hunter2"}
LOGIN_URL = f"{BASE_URL}/users/login"
HOME = {"id": ASSET, "displayName": "Home"}
CABIN = {"id": "asset2", "displayName": "Cabin"}
OLD_KEY = {"prefix": "a1b2c3d4", "displayName": "Old key", "permissions": ["device.read"],
           "lastUsedAt": "2026-01-02T03:04:05.000Z"}


@pytest.fixture
def api(aioclient_mock):
    """Mock an account; tests pass what differs."""

    def mock(assets=(HOME,), keys=(), login=None):
        aioclient_mock.clear_requests()
        aioclient_mock.post(LOGIN_URL, **(login or {"json": ok({"token": "jwt-secret"})}))
        aioclient_mock.get(f"{BASE_URL}/assets", json=ok(list(assets)))
        aioclient_mock.get(KEYS_URL, json=ok(list(keys)))
        aioclient_mock.post(KEYS_URL, json=ok({"key": "mok_new_x"}))
        aioclient_mock.get(DEVICES_URL, json=ok(DEVICES))
        return aioclient_mock

    return mock


async def start(hass):
    result = await hass.config_entries.flow.async_init("mocreo", context={"source": SOURCE_USER})
    return await submit(hass, result, LOGIN)


async def submit(hass, result, data):
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


def created_keys(mock):
    """The bodies of the requests that created a key."""
    return [c[2] for c in mock.mock_calls if c[0].lower() == "post" and str(c[1]) == KEYS_URL]


async def test_no_keys_creates_a_read_only_one(hass, api):
    mock = api()
    result = await start(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Mocreo: Home"
    assert result["data"] == {"api_key": "mok_new_x", "asset_id": ASSET}
    assert result["result"].unique_id == ASSET
    assert [body["permissions"] for body in created_keys(mock)] == [["device.read"]]


async def test_existing_keys_ask_first(hass, api):
    mock = api(keys=[OLD_KEY])
    result = await start(hass)
    assert result["type"] is FlowResultType.MENU
    assert "Old key" in result["description_placeholders"]["keys"]
    assert "a1b2c3d4" in result["description_placeholders"]["keys"]
    assert created_keys(mock) == []

    result = await submit(hass, result, {"next_step_id": "create_key"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(created_keys(mock)) == 1


async def test_existing_key_is_checked_and_used(hass, api):
    mock = api(keys=[OLD_KEY])
    result = await submit(hass, await start(hass), {"next_step_id": "existing_key"})
    mock.clear_requests()
    mock.get(DEVICES_URL, status=401)
    result = await submit(hass, result, {"api_key": "mok_a1b2c3d4_wrong"})
    assert result["errors"] == {"base": "invalid_api_key"}

    api(keys=[OLD_KEY])
    result = await submit(hass, result, {"api_key": " mok_a1b2c3d4_right "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["api_key"] == "mok_a1b2c3d4_right"
    assert created_keys(mock) == []


HA_KEY = {**OLD_KEY, "prefix": "e5f6", "displayName": "Home Assistant Integration"}


def key_changes(mock):
    """The requests that created or deleted keys, in order."""
    return [
        "create" if c[0].lower() == "post" else str(c[1]).rsplit("/", 1)[-1]
        for c in mock.mock_calls
        if str(c[1]).startswith(KEYS_URL) and c[0].lower() in ("post", "delete")
    ]


async def test_replace_deletes_only_selected_keys(hass, api):
    mock = api(keys=[OLD_KEY, HA_KEY])
    mock.delete(f"{KEYS_URL}/e5f6", status=204)
    result = await submit(hass, await start(hass), {"next_step_id": "replace_keys"})
    # Only keys this integration made are preselected.
    assert result["data_schema"]({}) == {"delete_keys": ["e5f6"]}

    result = await submit(hass, result, {"delete_keys": []})
    assert result["errors"] == {"base": "no_keys_selected"}
    assert key_changes(mock) == []

    result = await submit(hass, result, {"delete_keys": ["e5f6"]})
    assert result["data"]["api_key"] == "mok_new_x"
    assert key_changes(mock) == ["create", "e5f6"]
    assert not async_get_notifications(hass)


async def test_replace_at_key_limit(hass, api):
    keys = [{**OLD_KEY, "prefix": f"k{i}"} for i in range(10)]
    mock = api(keys=keys)
    mock.delete(f"{KEYS_URL}/k0", status=204)
    mock.delete(f"{KEYS_URL}/k1", status=404)  # Deleted elsewhere meanwhile
    result = await start(hass)
    assert result["menu_options"] == ["existing_key", "replace_keys"]
    result = await submit(hass, result, {"next_step_id": "replace_keys"})
    result = await submit(hass, result, {"delete_keys": ["k0", "k1"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert key_changes(mock) == ["k0", "create", "k1"]
    assert not async_get_notifications(hass)


async def test_failed_create_keeps_old_keys(hass, api, aioclient_mock):
    aioclient_mock.post(LOGIN_URL, json=ok({"token": "t"}))
    aioclient_mock.get(f"{BASE_URL}/assets", json=ok([HOME]))
    aioclient_mock.get(KEYS_URL, json=ok([HA_KEY]))
    aioclient_mock.post(KEYS_URL, status=500)
    result = await submit(hass, await start(hass), {"next_step_id": "replace_keys"})
    result = await submit(hass, result, {"delete_keys": ["e5f6"]})
    assert (result["step_id"], result["errors"]) == ("check_keys", {"base": "api_key_failed"})
    assert key_changes(aioclient_mock) == ["create"]


async def test_failed_delete_keeps_new_key_and_notifies(hass, api):
    mock = api(keys=[HA_KEY])
    mock.delete(f"{KEYS_URL}/e5f6", status=500)
    result = await submit(hass, await start(hass), {"next_step_id": "replace_keys"})
    result = await submit(hass, result, {"delete_keys": ["e5f6"]})
    assert result["data"]["api_key"] == "mok_new_x"
    (notification,) = async_get_notifications(hass).values()
    assert "e5f6" in notification["message"]


@pytest.mark.parametrize("failing", ["get", "post"])
async def test_key_errors_check_again(hass, api, aioclient_mock, failing):
    """Not knowing whether a key exists must never lead to creating one."""
    aioclient_mock.post(LOGIN_URL, json=ok({"token": "t"}))
    aioclient_mock.get(f"{BASE_URL}/assets", json=ok([HOME]))
    if failing == "get":
        aioclient_mock.get(KEYS_URL, status=500)
    else:
        aioclient_mock.get(KEYS_URL, json=ok([]))
        aioclient_mock.post(KEYS_URL, exc=TimeoutError())
    result = await start(hass)
    assert result["step_id"] == "check_keys"
    if failing == "get":
        assert created_keys(aioclient_mock) == []

    mock = api(keys=[OLD_KEY])
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.MENU
    assert created_keys(mock) == []


async def test_choose_asset(hass, api):
    api(assets=[CABIN, HOME])
    result = await start(hass)
    assert result["step_id"] == "select_asset"
    result = await submit(hass, result, {"asset_id": ASSET})
    assert result["title"] == "Mocreo: Home"


async def test_same_asset_twice(hass, api, entry):
    mock = api()
    result = await start(hass)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "already_configured")
    assert created_keys(mock) == []


@pytest.mark.parametrize(
    ("login", "error"),
    [
        ({"status": 400}, "invalid_auth"),
        ({"status": 401}, "invalid_auth"),
        ({"status": 403}, "forbidden"),
        ({"status": 500}, "cannot_connect"),
        ({"exc": TimeoutError()}, "cannot_connect"),
    ],
)
async def test_login_errors(hass, api, login, error):
    api(login=login)
    result = await start(hass)
    assert result["errors"] == {"base": error}
    api()
    assert (await submit(hass, result, LOGIN))["type"] is FlowResultType.CREATE_ENTRY


async def test_no_assets(hass, api):
    api(assets=[])
    assert (await start(hass))["errors"] == {"base": "no_assets"}


async def test_login_response_is_not_logged(hass, api, caplog):
    api(login={"json": ok({"unexpected": "jwt-secret"})})
    assert (await start(hass))["errors"] == {"base": "cannot_connect"}
    assert "contained no token" in caplog.text
    assert "custom_components.mocreo" in caplog.text
    ours = [r.getMessage() for r in caplog.records if "mocreo" in r.name]
    assert not any("jwt-secret" in m or "hunter2" in m for m in ours)


async def test_reauth(hass, api, entry):
    mock = api(assets=[CABIN], keys=[OLD_KEY])
    result = await entry.start_reauth_flow(hass)
    result = await submit(hass, result, LOGIN)
    assert result["errors"] == {"base": "wrong_account"}

    mock = api(keys=[OLD_KEY])
    result = await submit(hass, result, LOGIN)
    assert result["type"] is FlowResultType.MENU
    result = await submit(hass, result, {"next_step_id": "create_key"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "reauth_successful")
    assert entry.data == {"api_key": "mok_new_x", "asset_id": ASSET}
    assert len(created_keys(mock)) == 1
    assert len(hass.config_entries.async_entries("mocreo")) == 1
