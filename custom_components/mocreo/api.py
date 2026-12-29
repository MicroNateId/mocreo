"""API client for the MOCREO Smart System. See docs/mocreo_api.md."""
from typing import Any

import aiohttp

BASE_URL = "https://api.mocreo.com/v1"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)

API_KEY_NAME = "Home Assistant Integration"
# The integration only lists devices, so its key gets nothing else.
API_KEY_PERMISSIONS = ["device.read"]
MAX_API_KEYS = 10


class MocreoError(Exception):
    """The API could not be reached or returned an error."""

    status: int | None = None


class MocreoAuthError(MocreoError):
    """The credentials were rejected (HTTP 401)."""


class MocreoForbiddenError(MocreoError):
    """The credentials lack a permission (HTTP 403)."""


async def _async_request(
    session: aiohttp.ClientSession,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    json: dict[str, Any] | None = None,
) -> Any:
    """Make a request and return its result.

    Error messages must not contain response bodies: they can hold tokens and keys.
    """
    try:
        async with session.request(
            method, f"{BASE_URL}{path}", headers=headers, json=json, timeout=REQUEST_TIMEOUT
        ) as response:
            if response.status == 401:
                raise MocreoAuthError("Credentials rejected (HTTP 401)")
            if response.status == 403:
                raise MocreoForbiddenError("Permission denied (HTTP 403)")
            if not 200 <= response.status < 300:
                error = MocreoError(f"HTTP status {response.status}")
                error.status = response.status
                raise error
            if response.status == 204:
                return None
            data = await response.json()
    except TimeoutError as err:
        raise MocreoError("Request timed out") from err
    except (aiohttp.ClientError, ValueError) as err:
        raise MocreoError(f"Request failed: {err}") from err

    if not isinstance(data, dict) or not data.get("success"):
        raise MocreoError("The API reported a failure")
    return data.get("result")


class MocreoAccount:
    """A logged-in user account, used only while setting up."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        """Initialize the account."""
        self._session = session
        self._headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    async def async_login(
        cls, session: aiohttp.ClientSession, email: str, password: str
    ) -> "MocreoAccount":
        """Log in with email and password."""
        try:
            result = await _async_request(
                session, "POST", "/users/login", json={"email": email, "password": password}
            )
        except MocreoError as err:
            if err.status == 400:
                raise MocreoAuthError("Login rejected (HTTP 400)") from err
            raise
        result = result or {}
        token = result.get("access_token") or result.get("token")
        if not token:
            raise MocreoError("Login response contained no token")
        return cls(session, token)

    async def async_get_assets(self) -> list[dict[str, Any]]:
        """List the assets the account can access."""
        return await _async_request(self._session, "GET", "/assets", self._headers) or []

    async def async_get_api_keys(self, asset_id: str) -> list[dict[str, Any]]:
        """List an asset's API keys. Their secrets are not included."""
        path = f"/assets/{asset_id}/apikeys"
        return await _async_request(self._session, "GET", path, self._headers) or []

    async def async_create_api_key(self, asset_id: str) -> str:
        """Create a read-only API key and return it."""
        result = await _async_request(
            self._session,
            "POST",
            f"/assets/{asset_id}/apikeys",
            self._headers,
            {
                "displayName": API_KEY_NAME,
                "permissions": API_KEY_PERMISSIONS,
                "expiresAt": None,
            },
        )
        key = (result or {}).get("key")
        if not key:
            raise MocreoError("Response contained no API key")
        return key

    async def async_delete_api_key(self, asset_id: str, prefix: str) -> None:
        """Delete an API key. Whatever uses it stops working immediately."""
        path = f"/assets/{asset_id}/apikeys/{prefix}"
        try:
            await _async_request(self._session, "DELETE", path, self._headers)
        except MocreoError as err:
            if err.status != 404:  # Already gone
                raise


class MocreoApiClient:
    """Reads an asset's devices with an API key."""

    def __init__(self, api_key: str, asset_id: str, session: aiohttp.ClientSession) -> None:
        """Initialize the API client."""
        self._headers = {"X-API-Key": api_key}
        self._asset_id = asset_id
        self._session = session

    async def async_get_devices(self) -> dict[str, dict[str, Any]]:
        """Fetch the asset's devices, keyed by ID. Raises MocreoError on failure."""
        result = await _async_request(
            self._session, "GET", f"/assets/{self._asset_id}/devices", self._headers
        )
        devices = {}
        for dev in result or []:
            if not (dev_id := dev.get("id")):
                continue
            attributes = dev.get("attributes") or {}
            labels = attributes.get("labels") or {}
            devices[dev_id] = {
                "id": dev_id,
                "name": labels.get("displayName") or dev.get("name") or f"Mocreo {dev.get('model')}",
                "model": dev.get("model"),
                "type": dev.get("type"),
                "properties": dev.get("properties") or {},
                "attributes": attributes,
            }
        return devices
