# FlowForge API

All routes are served by the Python (FastAPI) backend under `/api` (interactive OpenAPI docs at `/api/docs` in development only; they are switched off when `APP_ENV=production`).
Authentication is a signed, `HttpOnly`, `SameSite=Lax` session cookie (`ff_session`) — or `Authorization: Bearer <jwt>`. Tokens carry unique session IDs; logout revokes the current token in the database, including bearer sessions.
Validation errors return HTTP 422 with an `errors` array.

| Area | Method & path | Permission | Notes |
|---|---|---|---|
| auth | `POST /auth/login` (`remember`: false gives a browser-session cookie, 8 h max) · `POST /auth/logout` · `GET /auth/me` · `GET /auth/config` · `GET /auth/demo-roles` · `POST /auth/demo-login` · `POST /auth/demo-public-login` · `POST /auth/forgot` · `POST /auth/reset` | public / session | bcrypt, persistent login throttling, audited. `me` also returns `org_name` and `api_docs`. `config` reports `{demo_login, demo_role_switch, password_reset}`. `demo-login` requires `{role}` and uses one of the five seeded identities only; it is 404 unless `DEMO_ROLE_SWITCH=1` and `APP_ENV` is not production. `demo-roles` is also 404 when role switching is unavailable. `demo-public-login` retains the legacy `DEMO_PUBLIC_LOGIN` manager session. `forgot` answers identically for every address and is 404 unless an email provider (`RESEND_API_KEY` or `SMTP_HOST`) and `APP_URL` are set; links are single-use, hashed at rest, at most 3 per account per hour, plus `FORGOT_IP_LIMIT` (10) per client address and `FORGOT_GLOBAL_LIMIT` (200) overall per hour (429 with `Retry-After`). `reset` needs a password of 14 to 72 bytes (bcrypt's limit counts bytes, so accented or non-Latin characters use more than one) |
| functions | `GET /functions` · `GET /functions/{key}` (data-defined functions include their published workflow) · `GET /functions/procurement/scenarios` | workflows:read | scenarios is an empty list unless the caller holds `demo:run` |
| | `POST /functions/procurement/demo` | demo:run (manager, admin) | `{scenario}`; runs a scripted scenario (with injected faults) through the workflow engine in the caller's organisation → 202. Available only when `FF_DEMO_MODE` is on |
| | `POST /functions/sourcing/run` | workflows:operate | `{text}`, up to 500 characters; starts a Company Sourcing run; 422 if the request cannot be turned into a search |
| requests | `POST /requests` · `GET /requests` · `GET/PATCH /requests/{id}` · `POST /requests/{id}/execute` | requests:create | extraction on create; PATCH = human correction; execute → 202, or 409 if already executed (the request is claimed atomically and a request can only ever have one workflow); budget must be at least 1 |
| workflows | `GET /workflows` · `GET /workflows/{id}` · `GET /workflows/{id}/steps` · `GET /workflows/{id}/audit` | workflows:read | requesters see only their own |
| | `POST /workflows/{id}/retry` · `POST /workflows/{id}/cancel` | workflows:operate | retry resumes persisted state |
| fulfilment | `POST /workflows/{id}/goods-receipt` | the requester or workflows:operate | `{quantity, condition_ok, received_on, note}`; the total received so far, so posting again corrects it |
| | `POST /workflows/{id}/vendor-confirmation` · `POST …/vendor-decline` · `POST …/invoice` | workflows:operate | enter on the vendor's behalf; same bodies as the vendor portal |
| vendor portal | `GET /vendor-portal/{token}` · `POST …/confirm` · `POST …/decline` · `POST …/invoice` | the signed link | `{eta_date, reference, tracking}` · `{reason}` · `{invoice_number, quantity, unit_price, total}`; 404 for a bad or replaced link, 409 once answered or closed, 60 calls a minute per order |
| workflow-steps | `GET /workflow-steps/{id}` | workflows:read | node inspector |
| approvals | `GET /approvals` · `GET /approvals/{id}` · `POST /approvals/{id}/decision` | approvals:read / approvals:decide | approve, reject, modify, escalate; separation of duties enforced |
| exceptions | `GET /exceptions` · `GET /exceptions/summary` · `GET /exceptions/{id}` | exceptions:read | exception review and resolution |
| policies | `GET /policies` · `PATCH /policies/{id}` | policies:read / policies:write | validated, versioned and audited |
| vendors | `GET /vendors` · `PATCH /vendors/{id}` | vendors:read / vendors:write | |
| integrations | `GET /integrations` · `POST /integrations/{key}/check` · `PATCH /integrations/{key}` | integrations:read / integrations:manage | erp, vendor_db, hr, crm, accounting and documents are live FlowForge-native systems of record; email is live when `RESEND_API_KEY` or `SMTP_HOST` is set, market_intel when `OLOSTEP_API_KEY` is set, and people_data when `CRUSTDATA_API_KEY` is set |
| system | `GET /system/health` | public | checks the database connection. `/api/health` is served by Next.js |
| audit | `GET /audit` · `GET /audit/verify` | audit:read | verify recomputes the hash chain; forks from concurrent writers are reported, not failed |
| dashboard | `GET /dashboard/summary` · `GET /dashboard/observability` | dashboard:read | keep metrics scoped to the authenticated organisation |
| explainability | `GET /workflows/{id}/explanation` · `GET /workflows/{id}/cost` | workflows:read | explanation is built only from stored facts (no model call); cost is an estimate from the `ROI_*` assumptions |
| action center | `GET /action-center` | workflows:read | approvals, exceptions and failed workflows in one list: overdue (24h+) first, then yours, then oldest |
| analytics | `GET /analytics/overview?days=` | dashboard:read (not requesters) | automation rate, human intervention, durations, approval latency, failure reasons, estimated savings with the assumptions used |
| policy simulator | `POST /policies/simulate` | policies:write | replays recorded workflows (or one what-if purchase) through the real policy and decision engines; writes nothing |
| workflow builder | `GET /builder/templates` · `GET /builder/definitions` · `GET /builder/definitions/{id}` | workflows:read | definitions are data (typed steps), never code |
| | `POST /builder/definitions` · `PUT /builder/definitions/{id}` · `POST …/{id}/new-version` · `POST …/{id}/publish` · `POST …/{id}/archive` | policies:write | drafts are editable; published versions are immutable; publishing requires at least one test case and all passing |
| | `POST /builder/test` · `POST /builder/definitions/{id}/tests/run` | workflows:read | test mode: dry run with no database writes and nobody asked |
| | `POST /builder/definitions/{id}/run` | workflows:operate | starts a published version; the workflow stays pinned to that version; the starter cannot approve it |

## Sign-in throttling

Login attempts are persisted in the database so limits apply across API workers and restarts. Deployments should additionally apply edge-level limits to public and expensive endpoints.

## Demo data

Demo accounts and history are created only when `FF_SEED=1` and an explicit `DEMO_PASSWORD` is supplied. Keep `FF_SEED=0` in production. Production must provision the first organisation and administrator through a controlled bootstrap process; do not enable demo seeding for production identities.

## Request body example

```json
POST /api/requests
{ "source": "text", "text": "I need a laptop for a new employee joining next Monday. Budget is ₹1,00,000." }
```

## Workflow builder step types

`extract` (reads the request into `item`, `category`, `quantity`, `amount`, `purpose`, …) · `rule` (conditions joined by AND; `on_fail` is `approval` to flag the case or `block` to send it to a manager for review) · `approval` (`role` approver/manager/admin, `when` always/flagged) · `notify` (recorded in the audit trail; with `channel: "email"` plus `to` (`requester` or an address) and optional `subject` it also sends mail through the email integration, which is real only when `RESEND_API_KEY` or `SMTP_HOST` is set. Dry runs and tests never send). Steps run in order. A missing value never satisfies a comparison, so an unreadable amount is flagged rather than auto-approved.
