"""Config flow for the MOCREO IoT Platform integration."""
import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    API_KEY_NAME,
    MAX_API_KEYS,
    MocreoAccount,
    MocreoApiClient,
    MocreoAuthError,
    MocreoError,
    MocreoForbiddenError,
)
from .const import CONF_ASSET_ID, DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

LOGIN_SCHEMA = vol.Schema(
    {vol.Required(CONF_EMAIL): str, vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}
)
API_KEY_SCHEMA = vol.Schema({vol.Required(CONF_API_KEY): PASSWORD_SELECTOR})


def _describe_keys(keys: list[dict[str, Any]]) -> str:
    """List API keys as Markdown, so the user can recognize theirs."""
    return "\n".join(
        f"- **{key.get('displayName') or 'Unnamed'}** (`mok_{key.get('prefix')}_…`), "
        f"permissions: {', '.join(key.get('permissions') or []) or 'none'}, "
        f"last used: {(key.get('lastUsedAt') or 'never')[:10]}"
        for key in keys
    )


class MocreoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MOCREO IoT Platform."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._account: MocreoAccount | None = None
        self._assets: dict[str, str] = {}
        self._asset_id: str = ""
        self._keys: list[dict[str, Any]] = []

    async def _async_login(self, user_input: dict[str, Any]) -> str | None:
        """Log in and load the assets. Returns an error key on failure."""
        try:
            self._account = await MocreoAccount.async_login(
                async_get_clientsession(self.hass),
                user_input[CONF_EMAIL],
                user_input[CONF_PASSWORD],
            )
            assets = await self._account.async_get_assets()
        except MocreoAuthError:
            return "invalid_auth"
        except MocreoForbiddenError:
            return "forbidden"
        except MocreoError as err:
            _LOGGER.warning("MOCREO login failed: %s", err)
            return "cannot_connect"
        self._assets = {
            asset["id"]: asset.get("displayName") or f"Asset {asset['id'][:8]}"
            for asset in assets
        }
        return None if self._assets else "no_assets"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Log in."""
        errors = {}
        if user_input is not None:
            if error := await self._async_login(user_input):
                errors["base"] = error
            elif len(self._assets) == 1:
                return await self._async_use_asset(next(iter(self._assets)))
            else:
                return await self.async_step_select_asset()
        return self.async_show_form(step_id="user", data_schema=LOGIN_SCHEMA, errors=errors)

    async def async_step_select_asset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose an asset if the account has several."""
        if user_input is not None:
            return await self._async_use_asset(user_input[CONF_ASSET_ID])
        return self.async_show_form(
            step_id="select_asset",
            data_schema=vol.Schema({vol.Required(CONF_ASSET_ID): vol.In(self._assets)}),
        )

    async def _async_use_asset(self, asset_id: str) -> ConfigFlowResult:
        """Continue with an asset, unless it is already set up."""
        self._asset_id = asset_id
        if self.source != SOURCE_REAUTH:
            await self.async_set_unique_id(asset_id)
            self._abort_if_unique_id_configured()
            # Entries from before 2.1 may not have a unique ID yet.
            self._async_abort_entries_match({CONF_ASSET_ID: asset_id})
        return await self.async_step_check_keys()

    async def async_step_check_keys(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Look for existing API keys, and ask before adding another."""
        assert self._account is not None
        try:
            self._keys = await self._account.async_get_api_keys(self._asset_id)
        except MocreoError as err:
            _LOGGER.warning("Could not list MOCREO API keys: %s", err)
            return self.async_show_form(
                step_id="check_keys", errors={"base": "api_key_list_failed"}
            )
        if not self._keys:
            return await self.async_step_create_key()
        return await self.async_step_api_key()

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask whether to use an existing key or create a new one."""
        options = ["existing_key", "create_key", "replace_keys"]
        if len(self._keys) >= MAX_API_KEYS:
            options.remove("create_key")
        return self.async_show_menu(
            step_id="api_key",
            menu_options=options,
            description_placeholders={"keys": _describe_keys(self._keys)},
        )

    async def async_step_existing_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Use an existing key. MOCREO never shows its secret again, so ask for it."""
        errors = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            client = MocreoApiClient(
                api_key, self._asset_id, async_get_clientsession(self.hass)
            )
            try:
                await client.async_get_devices()
            except (MocreoAuthError, MocreoForbiddenError):
                errors["base"] = "invalid_api_key"
            except MocreoError as err:
                _LOGGER.warning("Could not check the MOCREO API key: %s", err)
                errors["base"] = "cannot_connect"
            else:
                return self._async_finish(api_key)
        return self.async_show_form(
            step_id="existing_key",
            data_schema=API_KEY_SCHEMA,
            errors=errors,
            description_placeholders={"keys": _describe_keys(self._keys)},
        )

    async def async_step_create_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a new read-only key."""
        assert self._account is not None
        try:
            api_key = await self._account.async_create_api_key(self._asset_id)
        except MocreoError as err:
            _LOGGER.warning("Could not create a MOCREO API key: %s", err)
            # Check again on retry: after a timeout the key may exist after all.
            return self.async_show_form(
                step_id="check_keys", errors={"base": "api_key_failed"}
            )
        return self._async_finish(api_key)

    async def async_step_replace_keys(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a new key and delete the old ones the user selects."""
        assert self._account is not None
        errors = {}
        if user_input is not None:
            if not (prefixes := user_input["delete_keys"]):
                errors["base"] = "no_keys_selected"
            else:
                try:
                    # Create first, so a failure leaves the old keys working. At the
                    # limit that is impossible, so one has to go beforehand.
                    if len(self._keys) >= MAX_API_KEYS:
                        await self._account.async_delete_api_key(self._asset_id, prefixes[0])
                        prefixes = prefixes[1:]
                    api_key = await self._account.async_create_api_key(self._asset_id)
                except MocreoError as err:
                    _LOGGER.warning("Could not replace MOCREO API keys: %s", err)
                    return self.async_show_form(
                        step_id="check_keys", errors={"base": "api_key_failed"}
                    )
                await self._async_delete_keys(prefixes)
                return self._async_finish(api_key)

        names = {
            key["prefix"]: f"{key.get('displayName') or 'Unnamed'} (mok_{key['prefix']}_…)"
            for key in self._keys
            if key.get("prefix")
        }
        ours = [
            key["prefix"]
            for key in self._keys
            if key.get("prefix") and key.get("displayName") == API_KEY_NAME
        ]
        return self.async_show_form(
            step_id="replace_keys",
            data_schema=vol.Schema(
                {vol.Required("delete_keys", default=ours): cv.multi_select(names)}
            ),
            errors=errors,
            description_placeholders={"keys": _describe_keys(self._keys)},
        )

    async def _async_delete_keys(self, prefixes: list[str]) -> None:
        """Delete keys. A failure must not lose the new key, so only report it."""
        assert self._account is not None
        failed = []
        for prefix in prefixes:
            try:
                await self._account.async_delete_api_key(self._asset_id, prefix)
            except MocreoError as err:
                _LOGGER.warning("Could not delete MOCREO API key mok_%s: %s", prefix, err)
                failed.append(f"`mok_{prefix}_…`")
        if failed:
            persistent_notification.async_create(
                self.hass,
                "The new key works, but these old API keys could not be deleted and are "
                f"still valid: {', '.join(failed)}. Delete them at app.mocreo.com under "
                "Integrations > API Keys.",
                title="MOCREO: old API keys not deleted",
                notification_id=f"{DOMAIN}_old_keys_{self._asset_id}",
            )

    def _async_finish(self, api_key: str) -> ConfigFlowResult:
        """Create the entry, or give the existing one its new key."""
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates={CONF_API_KEY: api_key}
            )
        return self.async_create_entry(
            title=f"Mocreo: {self._assets[self._asset_id]}",
            data={CONF_API_KEY: api_key, CONF_ASSET_ID: self._asset_id},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start over after the API key was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Log in again to replace the API key."""
        errors = {}
        if user_input is not None:
            asset_id = self._get_reauth_entry().data[CONF_ASSET_ID]
            if error := await self._async_login(user_input):
                errors["base"] = error
            elif asset_id not in self._assets:
                errors["base"] = "wrong_account"
            else:
                return await self._async_use_asset(asset_id)
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=LOGIN_SCHEMA, errors=errors
        )
