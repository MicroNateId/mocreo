# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Home Assistant custom integration (`mocreo` domain, distributed through HACS as `MicroNateId/mocreo`) that polls the MOCREO cloud API (`https://api.mocreo.com/v1`) for temperature, humidity, water-leak and freezer sensors. It is cloud polling, not local, and is unofficial (not affiliated with MOCREO).

Read `docs/mocreo_api.md` before touching anything that calls the API. It covers endpoints, the two auth schemes, permissions, limits and value encodings, with links to the official spec.

## Commands

Run from the repo root. There is no build step or linter. CI is `.github/workflows/tests.yml`.

```sh
pip install -r requirements_test.txt          # Python 3.14; brings its own Home Assistant core

python -m pytest                              # full suite, as in CI (includes the live tests below)
python -m pytest tests/test_init.py           # one file
python -m pytest tests/test_config_flow.py::test_existing_keys_ask_first   # one test

node --test tests/frontend/mocreo-card.test.mjs   # Lovelace card tests
```

- The Python tests run a real Home Assistant core, which does not run on Windows; use WSL there. If every test errors on `habluetooth`, install the version pinned in Home Assistant's `package_constraints.txt`, as CI does.
- `tests/test_live_system.py` connects over SSH to the host alias `HomeAssistant` and reads the deployed component's files, `ha core logs`, and the recorder DB. It skips if the host is unreachable; otherwise it checks the **deployed** version, not the working tree, so a failure may have nothing to do with local changes.
- `generate_api_key.py` is a standalone interactive script that repeats the login, asset and API-key steps.

## Architecture

**API client.** `api.py` has two clients: `MocreoAccount` (email/password login, bearer token, setup only) and `MocreoApiClient` (API key, runtime polling). Both raise `MocreoError` or its subclasses `MocreoAuthError` (401) and `MocreoForbiddenError` (403). Never put response bodies in errors or logs; they can hold tokens and keys.

**Setup.** `config_flow.py` logs in, picks an asset (automatic if there is only one), then lists the asset's API keys. MOCREO never returns an existing key's secret, so if there are keys the user chooses between pasting one, creating another, and replacing (create, then delete the keys they select). Replacing creates first so a failure leaves the old keys working; only at the 10-key limit does one get deleted beforehand. A key is created without asking only when the asset has none, and never when listing failed. New keys get only `device.read`. The entry stores `api_key` and `asset_id`; its unique ID is the asset ID (older entries get theirs in `async_setup_entry`). Reauth reuses the same steps and updates the entry.

**Data flow.** `__init__.py` builds one `DataUpdateCoordinator` per config entry (60 s interval), stored at `hass.data["mocreo"][entry_id]`. `MocreoApiClient.async_get_devices()` makes a single request for all devices and returns `{device_id: {id, name, model, type, properties, attributes}}`. Every entity reads from that dict.

- Errors must propagate out of the client. A rejected key becomes `ConfigEntryAuthFailed` (starts reauth) and anything else `UpdateFailed` (entities unavailable, setup retried). Returning empty data instead made leak sensors read "dry" during outages.
- `temperature` and `humidity` arrive in hundredths and are divided by 100 in `sensor.py`. Temperature is reported as °C; Home Assistant handles unit conversion.

**Entities.** Both platforms add entities for new devices and properties as they appear in coordinator updates. To support a new measurement, add it to `SUPPORTED_FIELDS` and to the `if/elif` chain in `MocreoSensor.__init__`. `water_leak` is exposed as both a sensor and a moisture binary sensor. Every device gets an Online binary sensor, whose icon is chosen by matching substrings of the model name. Unique IDs are `mocreo_{device_id}_{field}`; changing that format orphans users' existing entities.

**Lovelace card.** `mocreo-card.js` is plain JavaScript with no bundler. `__init__.py` serves it at `/mocreo_static/mocreo-card.js` and injects it into the frontend. The first copy to call `customElements.define` wins, so a stale copy loaded from `/local/` or a dashboard resource can mask a newer one.

- The card lists every device whose entities have `platform === 'mocreo'` in the frontend's entity registry (`hass.entities`), grouped by `device_id` and named from `hass.devices`. Don't match on names or entity IDs: users rename them, which broke the earlier version. Names go into `innerHTML`, so pass them through `escapeHtml`.

## Home Assistant compatibility

- The minimum version is declared in `hacs.json` (2024.11, for the reauth helpers in `config_flow.py`).
- `__init__.py` pre-imports the platform modules in an executor to avoid Home Assistant's blocking-import warnings in the event loop.
- `manifest.json` keys must be ordered `domain`, `name`, then alphabetical (hassfest), and `hacs.json` accepts only HACS's schema keys. Both have caused validation-fix releases.

## Releases

Bump `version` in `custom_components/mocreo/manifest.json` with each release. Commit subjects end with the version, e.g. `Fix hacs.json schema and repository topics (v2.0.10)`, and each version has a matching `vX.Y.Z` tag and GitHub release.
