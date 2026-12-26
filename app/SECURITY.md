# Security Policy

## Reporting a Vulnerability

**Please do NOT report security vulnerabilities through public GitHub issues.**

Report vulnerabilities via:

1. GitHub Security Advisories (preferred)

### What to Include

- Vulnerability type
- Affected file paths
- Reproduction steps
- Proof-of-concept code
- Impact assessment

Remove real phone numbers, addresses and credentials from reports.

### Response Timeline

- Initial response: 48 hours
- Status update: 7 days
- Resolution: 30 days for critical issues

## Production settings

The defaults suit local development. Set these in production; example hostnames must be replaced.

| Variable | Value | Notes |
| --- | --- | --- |
| `DJANGO_DEBUG` | `False` | Defaults to `True` |
| `DJANGO_SECRET_KEY` | Long random value | Keep it out of source control |
| `DJANGO_ALLOWED_HOSTS` | `api.example.com` | No wildcard |
| `DJANGO_SECURE_COOKIES` | `True` | Covers session and CSRF cookies |
| `DJANGO_SECURE_SSL_REDIRECT` | `True` | Needs the next setting when behind a proxy |
| `DJANGO_BEHIND_TLS_PROXY` | `True` | See the condition below |
| `TRUSTED_PROXY_COUNT` | Usually `1` | Number of proxies in front of the app |
| `DJANGO_HSTS_SECONDS` | `3600`, later `31536000` | Raise only once HTTPS is proven |
| `CORS_ALLOWED_ORIGINS` | `https://portal.example.com` | Exact origins, no path |
| `CSRF_TRUSTED_ORIGINS` | `https://portal.example.com` | Include the scheme |
| `SESSION_COOKIE_SAMESITE` | `Lax` or `None` | See below |
| `CSRF_COOKIE_SAMESITE` | Same as the session cookie | See below |

### HTTPS

Terminate TLS at a reverse proxy, and make the app reachable only through it.

`DJANGO_BEHIND_TLS_PROXY=True` makes the app trust `X-Forwarded-Proto`. Without it, the redirect loops endlessly behind a proxy that forwards plain HTTP. It is only safe if the proxy always overwrites that header; otherwise a client can fake it.

- Health probes that use plain HTTP will be redirected. Send the header from the probe or exempt those paths.
- Any HSTS value above zero also applies to **every subdomain**. Confirm they all support HTTPS first, because browsers remember the setting.

### Cookies, CSRF and CORS

- Portal and API on the same site (`portal.example.com` and `api.example.com`): use `Lax`.
- Portal and API on unrelated domains: use `None`, which requires secure cookies. Some browsers block third-party cookies anyway, so sharing one domain is more reliable.
- The portal gets its token from the JSON body of `/api/v1/auth/csrf/`, not the cookie, fetches it again after login, and sends it as `X-CSRFToken` with every write.
- Credentials are allowed for every listed CORS origin. List only origins you control, and never `localhost` in production.
- CORS limits what browsers can read. It does not replace authentication.

## Access control

| Surface | Protection now |
| --- | --- |
| Staff API | Staff session. Writes need a suitable role or permission; deletes need an administrator or delete permission |
| Audit events | Administrators, or the audit view permission |
| Sensor ingestion | Device ID, token, one-time nonce, 5-minute window, rate limit |
| USSD callback | **None.** Anyone who can reach the URL can submit requests for any phone number |
| `/api/v1/docs/`, `/api/v1/schema/` | Staff only when `DJANGO_DEBUG=False`; open in development |
| `/schema-viewer/` | Available only in development |

Use named accounts, give each person the lowest role they need, and remove access when they leave. Require multi-factor authentication for hosting, database and source control accounts.

## Known gaps

| Priority | Gap | Action |
| --- | --- | --- |
| Before launch | The README reports that provider keys were committed in the past | Revoke and replace them; deleting the text is not enough |
| Before launch | USSD callback is unauthenticated | Restrict it to the gateway's addresses at the proxy, or use a secret the provider supports |
| Before launch | Login limits are counted separately by each worker | Use a shared cache. Also set `TRUSTED_PROXY_COUNT`; without it, clients can avoid limits by changing `X-Forwarded-For` |
| Before launch | `/admin/login/` has no login limit | Limit it at the proxy, and restrict by network or VPN where possible |
| Before launch | Logs are not collected centrally and there is no error tracker | See [INFRASTRUCTURE.md](INFRASTRUCTURE.md) |
| Next | CSV exports write resident-supplied text unchanged | Neutralise values starting with `=`, `+`, `-` or `@`, which spreadsheets may run as formulas. Keep phone numbers readable |
| Next | Some pinned packages are old, including `requests` 2.25.1 and `urllib3` 1.26.20 | Run a dependency audit and upgrade with tests |

## Secrets

- Keep production secrets in the host's secret store. Never put them in source control, tickets, chat or logs.
- `.env` and `ussd_app/.env` are for local development only.
- Use different credentials in development, staging and production.
- Replace a secret immediately if it may have been exposed, and when someone with access leaves.
- Changing `DJANGO_SECRET_KEY` signs everyone out.
- Give each sensor its own token, so one can be revoked without affecting the rest.

## Personal data

The database holds names, phone numbers, addresses, feedback and subscriptions. Audit events also keep copies of changed records, including deleted ones.

- Encrypt backups and exports, and limit who can open them.
- Do not use real resident data in development. Anonymise it for staging where possible.
- Keep personal data out of logs and error reports.
- **To do:** agree retention periods, including for audit events, and confirm which data protection laws apply.

## Automated security

No automated security checks are configured in this project folder. Recommended:

- [ ] CodeQL for Python
- [ ] Dependabot alerts and updates
- [ ] `pip-audit -r requirements.txt` in CI
- [ ] Secret scanning with push protection
- [ ] `python manage.py check --deploy` in CI

## Responding to an incident

1. **Contain:** block the affected route, account or device.
2. **Preserve:** save logs, audit events and a database snapshot before making changes.
3. **Replace:** rotate any credential that may be exposed.
4. **Recover:** fix the cause, restore if needed, and run the smoke tests in [QUALITY-ASSURANCE.md](QUALITY-ASSURANCE.md).
5. **Notify:** tell affected people and authorities as the law requires.
6. **Review:** record the cause and follow-up actions.

**To do:** name an incident owner and a backup contact.

## Launch checklist

- [ ] Production settings above applied
- [ ] `python manage.py check --deploy` run with production settings, and warnings resolved
- [ ] HTTPS redirect works without a loop, and cookies are marked `Secure`
- [ ] App and database are not directly reachable from the internet
- [ ] All "Before launch" gaps closed
- [ ] Log collection and error alerts tested
- [ ] Encrypted backup restored successfully
