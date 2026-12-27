# Infrastructure

How to run Bintraq in production, and what must be finished first. Local setup is in [README.md](README.md), security settings in [SECURITY.md](SECURITY.md), and release checks in [QUALITY-ASSURANCE.md](QUALITY-ASSURANCE.md).

Statements about current behaviour were checked against the code on 2026-12-27. Items marked **To do** are not implemented.

## Production gaps

| Area | Current state | Needed before launch |
| --- | --- | --- |
| Database | SQLite in development; PostgreSQL is mandatory when `DJANGO_DEBUG=False` | Provision PostgreSQL and move the data |
| Backups | None configured | Scheduled backups and a successful restore drill |
| Legacy coupling | Resolved: message signals live in `ussd_app`, and the `Admin` app has been deleted | Nothing |
| HTTPS | Settings are available but off by default | TLS proxy plus the settings in [SECURITY.md](SECURITY.md) |
| Static files | `collectstatic` writes to `staticfiles/` (Django admin and API docs only) | Serve that folder at `/static/` from the proxy |
| App server | No production WSGI server in `requirements.txt` | Add one |
| Logging and errors | Logs go to the console with request IDs; no error tracker | Collect the logs and add an error tracker |

## Target layout

```text
Portal, USSD gateway, sensors
            | HTTPS
    Reverse proxy (TLS, static files)
            | HTTP, private network
    WSGI server -> app.wsgi:application
            |
    PostgreSQL (private network) -> off-site backups
```

- Run the WSGI server from this folder, the one containing `manage.py`. Never use `runserver` in production.
- Gunicorn is a reasonable choice on Linux; it does not run on Windows.
- SMS calls run inside the USSD request. A slow provider holds a worker, so allow for that when choosing worker counts and timeouts. An outbox with a retry worker is the longer-term fix.

## Configuration

Set these as process environment variables from a secret store. They take precedence over `.env` files.

| Variable | Production value |
| --- | --- |
| `DJANGO_SECRET_KEY` | Long random value, identical for every worker |
| `DJANGO_DEBUG` | `False` (the default is `True`) |
| `DJANGO_ALLOWED_HOSTS` | API hostnames, comma-separated |
| `DATABASE_URL` | `postgresql://USER:PASSWORD@HOST:5432/NAME` |
| `POSTGRES_SSLMODE` | `verify-full`, with `PGSSLROOTCERT` set to the provider's CA file; otherwise `require` |
| `DJANGO_LOG_LEVEL` | `INFO` |

Integration variables are listed in [.env.example](.env.example); HTTPS, cookie, CSRF and CORS variables are in [SECURITY.md](SECURITY.md).

With `DJANGO_DEBUG=False`, the app refuses to start if `DJANGO_SECRET_KEY` or `DATABASE_URL` is missing. An unsupported `DATABASE_URL` or `POSTGRES_SSLMODE` is refused in every environment. This also applies to management commands such as `collectstatic`.

A `?sslmode=` inside `DATABASE_URL` is ignored; use `POSTGRES_SSLMODE`. `require` encrypts the connection but does not verify the server's certificate.

## Vercel

Vercel detects Django from `manage.py`, runs `collectstatic`, and serves the result at `/static/`. No `vercel.json` is needed.

- Set the project's **Root Directory** to `app`. `.python-version` pins the Python version.
- Set the variables above before the first deployment, plus the HTTPS variables in [SECURITY.md](SECURITY.md).
- Use the database provider's pooled connection string for `DATABASE_URL`, and set `DATABASE_TRANSACTION_POOLER=True` if the pooler runs in transaction mode.
- Vercel does not run migrations. Run `migrate` and `setup_api_roles` from a trusted machine, using the direct (unpooled) connection string.
- Give preview deployments their own database, never the production one.
- Management commands cannot run on Vercel, so the scheduled jobs below need another scheduler.
- Throttle counters are held in each instance's memory, so limits are approximate until a shared cache is configured.

## PostgreSQL

### Provision

1. Create separate staging and production databases, reachable only from the private network.
2. Create an application role that is not a superuser. It needs to own the schema if it also runs migrations.
3. Percent-encode special characters in the `DATABASE_URL` password.
4. Keep total connections below the server limit. Connections persist for 60 seconds (`CONN_MAX_AGE`), so allow at least one per worker thread.

### Move the SQLite data

Setting `DATABASE_URL` does not copy any records. Rehearse these steps in staging first.

The message signals ignore records loaded by `loaddata`, so loading does not create extra inbox messages. A test covers this.

1. Stop everything that writes: USSD callback, sensors, portal and admin.
2. Copy `db.sqlite3` somewhere safe and keep it until the move is signed off.
3. With `DATABASE_URL` unset and `DJANGO_DEBUG=True` for this shell only, export the data:

   ```sh
   python manage.py migrate
   python -X utf8 manage.py dumpdata --natural-foreign \
     --exclude contenttypes --exclude auth.permission \
     --exclude sessions --exclude admin.logentry \
     --exclude ussd_app.ussdrequest --exclude ussd_app.ussdsession \
     --exclude dustbin_sensor.sensoringestnonce \
     --output bintraq-data.json
   ```

   The exclusions are generated or short-lived records, plus the Django admin's own history. Keep `admin.logentry` if you need that history.
4. Set `DATABASE_URL` to the empty PostgreSQL database and load the data:

   ```sh
   python manage.py migrate
   python -X utf8 manage.py loaddata bintraq-data.json
   python manage.py setup_api_roles
   ```

5. Compare row counts for every exported model, and spot-check amounts, dates and message counts.
6. Create one test record to confirm new IDs do not collide, then run the smoke tests in [QUALITY-ASSURANCE.md](QUALITY-ASSURANCE.md).
7. Reopen traffic, then securely delete `bintraq-data.json`. It contains phone numbers, addresses and password hashes.

**Rollback:** before reopening traffic, return to the previous release and the saved `db.sqlite3`. This release will not run on SQLite with `DJANGO_DEBUG=False`. After reopening, new records exist only in PostgreSQL, so fix forward instead.

### Schema migrations

1. Commit migration files with the model change, and review them.
2. Take a backup, then run `python manage.py migrate --plan` followed by `python manage.py migrate`.
3. Run migrations once per release, not from every worker.
4. Split destructive changes over two releases: stop using the column first, remove it later. The previous version can then still run.

### Backups

Proposed starting targets, to be confirmed by the service owner:

| Item | Proposal |
| --- | --- |
| Maximum data loss | 24 hours with daily dumps; about 5 minutes with point-in-time recovery |
| Maximum recovery time | 4 hours |
| Retention | 7 daily, 4 weekly, 6 monthly |
| Storage | Encrypted, off the database host, restricted access |
| Restore drill | Before launch, then every quarter |

If the provider does not manage backups, schedule a dump. Supply the password through a `.pgpass` file, not the command line:

```sh
pg_dump --format=custom --file=bintraq-YYYYMMDD.dump --host=HOST --username=USER NAME
```

Restore drills go into a new, empty database, never over production:

```sh
pg_restore --no-owner --exit-on-error --host=HOST --username=USER --dbname=bintraq_restore bintraq-YYYYMMDD.dump
```

Point a staging instance at the restored database, check `/ready/`, compare row counts, and record how long it took. Alert when a backup fails or is overdue.

## Legacy Admin app

The React portal replaces the old HTML interface. The project's `Admin` app has been deleted and its URLs are gone, including `/`, `/login`, `/register/` and `/dashboard/`. Django's own admin at `/admin/` is unaffected.

Two behaviours moved out of it:

- **Inbox messages** are created in `ussd_app/signals.py`, once per new pickup, missed pickup or subscription, and once when a subscription's status changes. This is the same for USSD, the API and Django admin. Bulk operations such as `bulk_create()` and `QuerySet.update()` bypass signals.
- **Weather data** is refreshed by `python manage.py refresh_weather`, described below.

Dustbin application messages still come only from the USSD flow. The portal's message API has no named filter for them.

## Deploying a release

1. Pass the release checklist in [QUALITY-ASSURANCE.md](QUALITY-ASSURANCE.md).
2. Build a clean environment with `pip install -r requirements.txt`. Do not deploy the `api/` virtual environment from the parent folder; its packages are older than the pinned versions.
3. Back up the database.
4. Run `python manage.py migrate`, then `python manage.py collectstatic --noinput`.
5. Run `python manage.py setup_api_roles`. It resets the permissions of the standard groups.
6. Restart the workers, wait for `/ready/`, and run the smoke tests.

To roll back, redeploy the previous version. Reverse a migration only if that was tested in staging.

### Scheduled jobs

| Command | Schedule | Purpose |
| --- | --- | --- |
| `python manage.py prune_request_deduplication` | Daily | Clears old USSD responses, sensor nonces and expired sessions |
| `python manage.py refresh_weather --lat LAT --lon LON` | Every 15 to 30 minutes | Updates `/api/v1/environment/current/`. Needs `OPENWEATHERMAP_API_KEY` |

`refresh_weather` is now the only source of new weather data. Without coordinates it uses the old dashboard's location (0.4528, 32.6136), so pass the real service area. The API returns whichever location was updated last, so schedule only one.

## Logging and monitoring

Logs go to the console (standard error) at the level set by `DJANGO_LOG_LEVEL`. Each line includes the request ID that is returned as `X-Request-ID`, so a reported ID can be traced. SMS failures are logged without phone numbers.

**To do:**

- Collect the console output centrally and set a retention period.
- Keep the level at `INFO` or above.
- Add an error tracker such as Sentry, with personal data removed before sending.
- Log payment and unexpected sensor failures. That code still catches exceptions and returns without recording them.

| Signal | Suggested alert |
| --- | --- |
| `/health/` (process is running) | 2 failed checks in a row |
| `/ready/` (database connection opens) | 2 failed checks in a row |
| Server errors | Over 1% of requests for 5 minutes |
| USSD response time | 95th percentile over 3 seconds; adjust to the gateway's limit |
| SMS failures (`SMS send failed` in logs) | Any sustained rise |
| Sensors | Device marked stale at `/api/v1/devices/last-seen/` (staff login required) |
| Database | Storage over 80%, or connections near the limit |
| Backup, daily job, TLS certificate | Missed run, or under 14 days to expiry |
