# CloudPulse security model

CloudPulse is a portfolio project, but its check pipeline handles untrusted user input. This document records the controls that are implemented and the risks that remain.

## Threat model

The primary abuse cases are:

1. **SSRF** — a user submits a URL that makes the server reach an internal service, cloud metadata endpoint or loopback port.
2. **Stored credential abuse** — a user submits `https://user:password@host` and the credentials appear in logs or responses.
3. **Resource exhaustion** — very large responses, slow endpoints, redirect loops or rapid check requests.
4. **Cross-tenant access** — one analyst reads or modifies another analyst's monitors and history.
5. **Secret exposure** — metrics, cron or JWT signing secrets leak through a public endpoint.

## Implemented controls

### SSRF

`app/ssrf.py` enforces:

- only `http` and `https`;
- no usernames or passwords embedded in the URL;
- hostname required, scoped IPv6 addresses rejected;
- `localhost`, `*.localhost`, `*.local`, `*.internal`, `metadata.google.internal` and similar names rejected;
- all resolved IPv4/IPv6 addresses must be public;
- private (`10/8`, `172.16/12`, `192.168/16`), loopback (`127/8`, `::1`), link-local (`169.254/16`, `fe80::/10`), shared (`100.64/10`), reserved, documentation, multicast and unspecified ranges blocked;
- IPv4-mapped IPv6 addresses checked against the IPv4 rules;
- redirects are **not** followed by httpx. `app/checker.py` follows at most `MAX_REDIRECTS` hops manually and calls `validate_url` before every hop.

Response bodies are never downloaded. The checker uses `httpx` streaming and reads only status code and headers.

### Authentication and authorization

- Passwords hashed with bcrypt.
- JWT signed with `CLOUDPULSE_SECRET_KEY`.
- Every monitor/history/incident/anomaly query is scoped to the authenticated user.
- Monitor ownership is checked before read, update, delete and check operations.
- The first registered account becomes `admin`; later accounts are `analyst`.
- Registration can be disabled with `CLOUDPULSE_REGISTRATION_ENABLED=0`.
- Audit logs record account, monitor and check actions.

### Rate limiting

`app/ratelimit.py` enforces per-IP limits on authentication and per-user limits on checks. Counters live in the shared `rate_limit_counters` table, so every serverless instance pointing at the same database enforces one budget. If the database is unreachable, the limiter falls back to per-instance counting instead of failing requests.

### Secrets and exposure

- `METRICS_TOKEN` protects `/metrics` when set.
- `CRON_SECRET` is required for `/api/cron/check`; the endpoint returns `503` when unset.
- `/metrics` does not expose target URLs, only monitor names and ids.
- Error responses avoid echoing full internal stack traces.
- `.env` files are ignored; deployment values belong in the hosting provider's secret store.

### Data retention

Scheduled runs delete checks, anomalies and resolved incidents older than `RETENTION_DAYS` (default 30).

## Residual risks

- **DNS rebinding:** the hostname is resolved and validated, but the HTTP client performs its own resolution when connecting. A determined attacker controlling DNS could change the answer between validation and connection. A hardened deployment would connect to the validated IP and set the `Host` header, or use a transport that pins addresses.
- **Rate limiting is best-effort:** shared database counters coordinate instances, but a database outage degrades enforcement to per-instance counting.
- **JWT storage:** the dashboard stores tokens in `localStorage`, which is readable by any script in the origin. A production hardening step is httpOnly, short-lived cookies with CSRF protection.
- **User-controlled monitor names** appear in Prometheus labels. Label values are escaped, but operators should not treat monitor names as trusted display content.
- **TLS verification:** httpx verifies certificates by default. CloudPulse does not offer an option to disable verification.

## Reporting

This is a personal portfolio project. If you find a vulnerability, open a private security advisory on the GitHub repository rather than a public issue.
