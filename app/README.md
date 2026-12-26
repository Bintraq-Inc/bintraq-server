# Bintraq API

This folder contains the Django backend for the Bintraq Portal. The backend consists of the `ussd_app`, `gayaza_sensor`, `dustbin_sensor` and `api` modules. Its API namespace is `/api/v1/`, used by the React portal. The old HTML interface (`Admin/`) has been removed. USSD callbacks and Django admin remain available.

For a separate GitHub project beside the existing portal, **`bintraq-server`** is a clear repository/folder name. Renaming the outer repository folder is independent of Django imports. Keep the current Django package name (`app`) and installed app labels internally while the portal integration stabilizes.

## Local setup

1. Create and activate a Python virtual environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to the root `.env` and set a private `DJANGO_SECRET_KEY`. Settings load the root `.env` and the existing `ussd_app/.env` for local development; real process environment variables take precedence. Keep both files private.
4. Run `python manage.py migrate` to add the audit log and sensor replay-protection table. Existing model tables and migration history are retained.
5. Create a staff user with `python manage.py createsuperuser`, then run `python manage.py runserver`.

After migrations, run `python manage.py setup_api_roles`, then assign staff users to `read_only`, `operators`, or `administrators` in Django admin. The command is safe to rerun and resets those groups' API permissions.

In development the default database remains the existing `db.sqlite3`. PostgreSQL is selected with a `DATABASE_URL`, which is mandatory when `DJANGO_DEBUG=False`, after provisioning the database and planning a data migration; setting the URL does not copy the SQLite records.

## API routes

- `GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`, `GET /api/v1/auth/me/`
- CRUD and workflow APIs for pickups, missed pickups, subscriptions, applications, feedback, and messages under `/api/v1/`
- Read APIs for `/api/v1/dustbins/`, `/api/v1/bin-status/`, and cached `/api/v1/environment/current/`
- `/api/v1/analytics/overview/`, `/api/v1/analytics/series/`, `/api/v1/audit-events/`, and `/api/v1/reports/{resource}/?format=csv|pdf`
- OpenAPI schema and Swagger UI at `/api/v1/schema/` and `/api/v1/docs/`
- Liveness endpoint: `/health/`
- Database readiness endpoint: `/ready/`

Staff API access requires an authenticated staff account. Safe reads are available to staff; create and update actions require an operator/administrator role or matching Django model permission. Deletes require an administrator role or the specific Django delete permission. Feedback and sensor/device data are read-only through the staff API. Session-authenticated unsafe requests require the CSRF token returned by the CSRF bootstrap endpoint.

Configure the SPA origin explicitly through `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`. For cross-site deployment, serve over HTTPS, set `DJANGO_DEBUG=False`, list every host in `DJANGO_ALLOWED_HOSTS`, and set secure cookies plus an appropriate `SameSite=None` policy. Do not use wildcard CORS with credentials. Local development defaults to `DEBUG=True` so the existing HTTP runserver workflow remains usable.

The portal contract uses aliases such as `phone`, `name`, and `plan`, lower-case missed-pickup states, `/auth/me/` role/permission fields, and `/reports/bin-status/`; the API serializers map these onto the unchanged Django model fields. For local Vite live mode, set the portal’s `VITE_API_BASE_URL` to `http://localhost:8000/api/v1` (use `localhost` consistently) and set the backend CORS and CSRF trusted origins to `http://localhost:5173`. The current Vite config has no `/api` development proxy.

Waste pickups do not have a timestamp field: `pickup_day` is a legacy string, not a guaranteed calendar date. The API rejects date-range filtering for pickups instead of returning misleading results. Other dated resources accept both `start_date`/`end_date` and the portal’s `date_from`/`date_to` parameters.

## Device status ingestion

`POST /devices/bin-status/` requires an `X-Device-ID` present in the `SENSOR_DEVICE_TOKENS` JSON environment setting, its matching `X-Device-Token`, a unique `X-Device-Nonce`, and a payload with `location`, numeric `distance`, `status` (`EMPTY`, `HALF`, or `FULL`), and a recent ISO-8601 `timestamp`. Requests older than five minutes and repeated nonces are rejected, and each device is limited to 60 requests per minute by default. The device ID is stored on each new reading; older readings keep an empty ID. Staff can inspect reading-derived freshness at `/api/v1/devices/last-seen/`; this is an estimate based on latest reading, not a separate heartbeat. The old `/receive_bin_status/` URL remains, with the same credential and validation requirements.

USSD flow state is stored in the database so it survives worker restarts. Schedule `python manage.py prune_request_deduplication` daily; it removes cached USSD responses and replay nonces after 24 hours and expired USSD sessions after five minutes. Schedule `python manage.py refresh_weather` to keep the cached environment data current.

See [INFRASTRUCTURE.md](INFRASTRUCTURE.md), [QUALITY-ASSURANCE.md](QUALITY-ASSURANCE.md) and [SECURITY.md](SECURITY.md) for production guidance.

## Production blockers

- Replace all committed provider credentials and rotate any keys that were previously exposed. Environment-based settings remove secrets from runtime source but do not revoke old keys.
- Set production `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, HTTPS/proxy settings, CORS/CSRF origins, and secure cookies.
- South Sudan pricing and currency have not been approved. Existing model pricing and the payment adapter remain legacy UGX behavior; `CURRENCY_CODE` and `MOMO_CURRENCY` default to `UGX` and must not be presented as SSP. Set approved Juba pricing and currency before charging residents.
- The existing data model has no pickup creation timestamp, AQI history, or registered sensor-device inventory. New sensor readings carry a device ID, but the API does not invent old device identities or weather history.
- SMS and payment calls still run synchronously in the USSD flow. A durable outbox and retry worker remain a next-stage item.
- Plan PostgreSQL data transfer, backups, retention, restore drills, and provider/device credential rotation before external production use.
