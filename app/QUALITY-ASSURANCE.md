# Quality Assurance

What to check before a Bintraq release. Deployment steps are in [INFRASTRUCTURE.md](INFRASTRUCTURE.md) and security settings in [SECURITY.md](SECURITY.md).

## Current state

Checked on 2026-12-27:

- All 25 tests pass, on SQLite only, with the versions pinned in `requirements.txt`.
- There are no missing migrations.
- The suite has not been run on PostgreSQL.
- No CI configuration exists in this project, so every check below is manual.

## Running the checks

From the folder containing `manage.py`, in an environment built from `requirements-dev.txt`:

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

With production environment variables set:

```sh
python manage.py check --deploy
```

From the parent folder, which holds `pyproject.toml`:

```sh
python -m pytest
python -m ruff check .
python -m black --check .
```

Pytest runs the same tests as `manage.py test`. Ruff and Black still report older code that predates this configuration; clean it up in a separate change so real edits stay easy to review.

To test on PostgreSQL, set `DATABASE_URL` to a development server and run `python manage.py test`. Django creates and deletes a separate `test_` database, so the role needs `CREATEDB`. Do not use the production server.

**To do:** run these automatically on every pull request, with the tests on PostgreSQL. Block merging when they fail.

## Coverage

| Area | Covered now | To add |
| --- | --- | --- |
| Staff API | Create, filters, transitions, pagination, CSV export, operator cannot delete | Read-only, cashier and administrator roles; anonymous access; PDF export |
| Login | CSRF required, successful login | Wrong password, non-staff user, throttling, logout |
| USSD | First menu, repeated request, final step of each flow, full dustbin application | Full pickup and subscription flows, invalid input, session expiry |
| Inbox messages | List, filters and creation from USSD, API and `loaddata` | Creation from Django admin |
| Sensors | Replay rejected | Wrong token, old timestamp, rate limit, invalid values |
| SMS and payments | None | Success, timeout and rejection, using mocks |
| Database | SQLite | PostgreSQL, including simultaneous USSD requests |
| Commands | `refresh_weather` | `setup_api_roles`, `prune_request_deduplication` |
| Production settings | Refuses unsafe values, HTTPS redirect behind a proxy, docs are staff-only | Cookies in a real browser |

Row locking (`select_for_update`) has no effect on SQLite, so simultaneous-request tests are only meaningful on PostgreSQL. Tests must never call real SMS or payment services.

## Inbox message rules

Tests in `ussd_app/tests.py` protect these rules, except where noted:

| Event | Messages |
| --- | --- |
| Pickup, missed pickup or subscription created by any channel | 1 |
| Subscription status changed | 1, naming the new status |
| Subscription saved without a status change | 0 |
| Dustbin application created by USSD | 1 |
| Dustbin application created by API | 0 (not tested; confirm this is wanted) |
| Data loaded with `loaddata` | 0 extra |

## Database move acceptance

- [ ] Full test suite passes on PostgreSQL
- [ ] Move rehearsed in staging with a copy of real data, handled as personal data
- [ ] Row counts match for every exported model
- [ ] Sampled amounts, dates and relationships match
- [ ] No extra messages after loading
- [ ] New records can be created after loading
- [ ] Backup restored into a separate database, with the time recorded

## Release checklist

- [ ] Checks above pass on the exact version being released
- [ ] `check --deploy` warnings are fixed or have a recorded reason
- [ ] New behaviour and bug fixes have tests
- [ ] Migrations reviewed and tried in staging
- [ ] Backup taken and rollback step known
- [ ] [SECURITY.md](SECURITY.md) launch checklist complete
- [ ] Smoke tests pass in staging

## Smoke tests

Run in staging, then the read-only ones in production.

| Check | Expected | Changes data |
| --- | --- | --- |
| `GET /health/` and `GET /ready/` | 200 | No |
| Open an `http://` address | One redirect to `https://`, no loop | No |
| `GET /api/v1/waste-pickups/` without logging in | 403 | No |
| Log in from the deployed portal, then reload | Still logged in; cookies marked `Secure` | Session only |
| Call the API from an origin that is not allowed | No CORS permission headers returned | No |
| Django admin page | Styles load | No |
| Trigger a test error in staging | Appears in the logs and error tracker | No |
| Complete a USSD pickup | Pickup, one message and an SMS | Yes |
| Resolve a missed pickup in the portal | Status changes and an audit event is recorded | Yes |
| Send a sensor reading twice with the same nonce | 200, then 409 | Yes |

## Reporting bugs

Include the environment, steps, expected and actual results, and the `X-Request-ID` response header. Remove phone numbers, addresses and credentials. Report security problems through [SECURITY.md](SECURITY.md) instead.

| Severity | Meaning | Release |
| --- | --- | --- |
| Critical | Data loss, exposed data, or the service is down | Blocked |
| High | A main flow fails with no workaround | Blocked |
| Medium | A workaround exists | Owner decides |
| Low | Cosmetic | Not blocked |
