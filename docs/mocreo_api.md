# MOCREO Smart System API

Condensed from MOCREO's documentation on 2026-12-28 (spec version 1.0.0). Items marked **Observed** come from this integration's live use, not from the docs.

- OpenAPI spec: <https://api.mocreo.com/v1/public/openapi.en.yaml> (rendered: <https://api.mocreo.com/v1/public/openapi>)
- API keys guide: <https://doc.mocreo.com/smart/guides/web-portal/api-keys>
- Docs index for all pages: <https://doc.mocreo.com/llms.txt>

## Two separate platforms

| | Smart System (supported here) | Sensor System (not supported) |
| :-- | :-- | :-- |
| App / portal | MOCREO Smart, app.mocreo.com | MOCREO Sensor, portal.mocreo.com |
| Hubs | H3, H5, H6 series | Older hubs |
| API | `https://api.mocreo.com/v1` | <https://mocreo.com/doc/webapi/index.html> (login token, no API keys) |

A login can work on both, so a Sensor System user can log in here and still get an empty asset list (issue #1).

## Authentication

Two schemes that are not interchangeable:

| Header | Used for | Obtained from |
| :-- | :-- | :-- |
| `Authorization: Bearer <token>` | `/assets` (list) and `/assets/{id}/apikeys` | `POST /users/login` with `{email, password}`; result has `token`, `refreshToken`. Expires; renew with `GET /users/refreshToken?refreshToken=` |
| `X-API-Key: mok_<prefix>_<secret>` | One asset and its devices | `POST /assets/{id}/apikeys` or the portal |

### API keys

- Bound to one asset. At most 10 per asset. Cannot be edited, only deleted and recreated.
- **The full key is returned only by the create call.** Listing returns `id, displayName, prefix, assetId, permissions, lastUsedAt, expiresAt`, never the secret, so an existing key can only be reused if the user kept a copy.
- Create body: `{displayName, permissions[], expiresAt}`; `expiresAt: null` never expires.
- Permissions: `asset.read`, `asset.update`, `device.read`, `device.update`, `membership.read`, `membership.update`, `membership.delete`. This integration needs only `device.read`.
- Limits per key: 1000 requests/hour and 3 concurrent; beyond that, HTTP 429. Polling every 60 s uses 60/hour.

## Endpoints

| Method and path | Auth | Permission |
| :-- | :-- | :-- |
| `POST /users/login` | none | |
| `GET /assets` | Bearer | |
| `GET`, `POST /assets/{assetId}/apikeys` | Bearer | |
| `DELETE /assets/{assetId}/apikeys/{prefix}` (returns 204) | Bearer | |
| `GET /assets/{assetId}` | API key | `asset.read` |
| `PATCH /assets/{assetId}`, `PATCH /assets/{assetId}/config` | API key | `asset.update` |
| `GET /assets/{assetId}/devices`, `.../devices/{deviceId}` | API key | `device.read` |
| `PATCH .../devices/{deviceId}/name` | API key | `device.update` |
| `GET .../devices/{deviceId}/signal`, `.../history`, `.../history/export` | API key | `device.read` |

## Responses

Always `{success, result, messages[], errors[{message, code}]}`. Codes: 400 bad request, 401 bad or missing credentials, 403 missing permission, 404, 429, 500.

Device: `id`, `assetId`, `type` (`HUB` or `NODE`), `model`, `name`, `updatedAt`, and

- `attributes`: `online`, `lastOnline`, `labels.displayName` (the user's name for it), `version.systemVersion`
- `properties`: `temperature`, `humidity`, `battery_percentage`, `water_leak`, `water_level`, `frozen`, depending on the model

| Property | Meaning |
| :-- | :-- |
| `temperature` | Always Celsius, whatever the asset's display unit |
| `water_leak` | 0 dry, 1 water |
| `water_level` | -1 top sensor leak, 0 no water, 1 bottom sensor leak, 2 low, 3 medium, 4 high |
| `frozen` | 0 not frozen, 1 freezing |

The value meanings are documented for the history endpoint; the device list is assumed to match.

**Observed:** the device list returns `temperature` and `humidity` in hundredths (2250 = 22.5), although the spec's examples show plain values (25.5). `sensor.py` divides by 100.

## Alternatives to polling

The portal can send asset events to a webhook (<https://doc.mocreo.com/smart/guides/web-portal/webhooks>), and H3, H5 and H6 hubs support local MQTT (<https://doc.mocreo.com/smart/reference/public-apis/mqtt-topic>). This integration uses neither.
