# Architecture

<img src="assets/architecture.svg" alt="FlowForge architecture overview" width="100%">

```
Browser ──► Next.js (App Router UI, /api/health, /api/* proxy) ──► FastAPI ──► PostgreSQL
                 │  instrumentation.js supervises the Python process        │
                 │                                                          ├─ workflows, steps, requests, approvals
                 │                                                          ├─ tool_executions (idempotency ledger)
                 │                                                          ├─ audit_events (append-only, hash-chained)
                 │                                                          └─ integrations, policies, vendors, metrics
                 └── adapters ──► Olostep (web research) · Crustdata (company/people data) · Resend or SMTP · native ERP/CRM/HR/…
```

## 1. Request lifecycle

```
text or form ─► extraction ─► request ─► workflow ─► steps … ─► outcome
                (LLM or rules)            │
                                          ├─ ingest → understand → policy check → vendor evaluation
                                          ├─ market_check (Olostep, best effort)
                                          ├─ decision     → Level 1 auto · Level 2 review · Level 3 human decides
                                          ├─ approval     → waits for a person (waiting_human) → resumes
                                          └─ purchase order → ERP update → fulfillment (waits for the vendor) → verification (waits for the
                                             delivery and the invoice) → complete   (an exception can interrupt any step)
```

A request is claimed for execution with one conditional `UPDATE`, so two clicks or two workers cannot start it twice, and a
unique index on `workflows.request_id` backs that up. Background execution runs on a thread pool (`services/runner.py`) with
renewable, database-backed ownership leases (two minutes, renewed every 30 seconds). A sweep at start-up and every 30 seconds
after that resumes workflows nobody owns. One look at start-up would not do: a crashed process still holds its leases for a while.

While a workflow is `waiting_external`, the input and the pause can cross. Whoever records an input commits it and then wakes the
waiting step; the engine commits the pause and then looks for the input again. In either order, one of the two notices the other.

## 2. Backend packages (`backend/app`, Python 3.11, FastAPI, SQLAlchemy, Pydantic)

| Package | Responsibility |
|---|---|
| `workflows/engine.py` | Reusable engine: steps, states (`pending`, `running`, `completed`, `failed`, `waiting_human`, `waiting_external`, `resolved`, `skipped`), conditions (skips), persisted context, approvals, completion criteria, rewind, retry, resume. Unexpected errors are logged with a reference and shown to users sanitised |
| `workflows/procurement.py` | The *only* procurement-specific code: step handlers, exception specs, resolvers, the definition |
| `services/builder.py`, `builder_templates.py` | The Workflow Builder: a published spec becomes a `WorkflowDefinition` at run time, so a function can be pure data |
| `services/seed.py` | Demo data and the data-defined functions (Expense Approval, IT Access, Invoice Processing) |
| `services/policy_engine.py` | Interprets policy rows (`rule_type` + params). Pure functions |
| `decisions/engine.py` | Level 1/2/3 autonomy from facts, the policy report and configurable thresholds, with a rule trace |
| `exceptions/engine.py` | detect → classify → recoverable? → retry → auto-resolve → escalate → record → resume |
| `services/approvals.py` | Approve / reject / modify / escalate, RBAC and separation of duties, then workflow resume |
| `services/fulfilment.py` | Vendor answers, goods receipts and invoices, and the signed vendor link |
| `agents/` | `extraction` (LLM with strict JSON and a deterministic fallback), `planner` (a plan per request from live policies and vendors; an LLM may add to it, never remove a check), `explain`, `llm` client, `tools` (the explicit tool registry) |
| `integrations/` | Adapters and clients: `adapters.py`, `native.py` (systems of record), `olostep.py`, `crustdata.py`, `email_templates.py`, `errors.py` |
| `workflows/sourcing.py` | The Company Sourcing function |
| `services/policy_simulator.py`, `explain_workflow.py` | Replays recorded runs against changed policies; explains a run from stored facts |
| `services/market_benchmark.py` | Deterministic verdict on Olostep evidence |
| `services/crustdata_*.py` | Lead finding, contact enrichment with a cost preview, hiring ranking |
| `services/audit.py` | Append-only audit events; each carries the previous event's hash, so tampering is detectable |
| `services/dashboard.py`, `analytics.py` | Dashboard, observability and estimated cost/savings, computed in SQL |
| `api/` | REST handlers: auth, requests, workflows, approvals, action-center, exceptions, analytics, builder, admin |
| `core/` | Config, database session, security (bcrypt, JWT, RBAC, DB-backed throttles) |

## 3. How an agent acts: the tool layer

AI never calls an external system directly. Everything goes through `agents/tools.py`:

```
step handler ─► sctx.tool("name", **args) ─► call_tool
                  1. is the tool registered?
                  2. is it in this step's allowed_tools?
                  3. is its scope in the definition's agent_scopes?
                  4. is it destructive without explicit human authorisation?   → any "no": audit tool.blocked, stop
                  5. idempotency key = hash(workflow, step, tool, args); a completed row replays its stored output
                  6. get_adapter(): refuses a disconnected integration, counts the call
                  7. the handler runs the adapter; the result is stored in tool_executions
                  8. audit tool.<name> with input, output, result and duration
```

| Tool group | Scope | Integration | Notes |
|---|---|---|---|
| ERP, accounting, vendors, documents, HR, CRM | per tool | FlowForge-native systems of record in PostgreSQL ([docs/SYSTEMS.md](SYSTEMS.md)) | `accounting.release_payment` is destructive and never granted |
| `email.send` | `email:send` | Resend over HTTPS, or SMTP; simulated when neither is set | |
| `market.research_price`, `market.vendor_signals` | `market:read` | `market_intel` (Olostep) | [docs/OLOSTEP.md](OLOSTEP.md) |
| `crustdata.find_companies`, `crustdata.preview_contact_cost`, `crustdata.rank_by_hiring` | `people_data:read` | `people_data` (Crustdata) | [docs/CRUSTDATA.md](CRUSTDATA.md) |
| `crustdata.enrich_contacts` | `people_data:contacts` | `people_data` | needs `approved_credits` |

The procurement agent is granted `AGENT_SCOPES` only. The `people_data:*` scopes are not in it, so those tools stay blocked
until a workflow grants them.

## 4. AI versus deterministic code

AI proposes (extraction, plans, explanations, research evidence). Deterministic Python decides and enforces (auth, RBAC,
policies, thresholds, price benchmarks, credit budgets, state, audit). Examples: a market price counts only if the cited page
contains it; a credit budget is checked before any spend; an AI plan cannot call a tool its step does not allow.
Without an LLM key, extraction uses a rule-based parser and says so (`extraction_engine = heuristic`).

## 5. Integrations

Each integration is a row per organisation (`integrations`: status, mode, latency, `calls_total`, `failures_total`) plus an
adapter class in `ADAPTER_CLASSES`. ERP, accounting, CRM, HR and document storage are **native systems of record**
(`integrations/native.py`) backed by the database and always `live`. Email, market intelligence and company data are live when their
key is set (`RESEND_API_KEY` or `SMTP_HOST`, `OLOSTEP_API_KEY`, `CRUSTDATA_API_KEY`); without it they are simulated and labelled. Provider
errors are `IntegrationError` subclasses that the tool layer turns into normal workflow exceptions, so the exception engine
handles them like any other failure.

## 6. Data and security

- **PostgreSQL**, schema managed by Alembic (see `database/README.md`). Notable guarantees: unique `workflows.request_id`,
  unique tool idempotency keys, indexes for the dashboard and audit queries, and an append-only, hash-chained audit trail.
- **Auth**: bcrypt (72-byte limit enforced), JWT cookie sessions with a per-user `session_version` (a password reset revokes every earlier session),
  role-based permissions, DB-backed login throttling and per-IP and global limits on password reset.
- **Tenancy**: data is scoped by organisation; credit budgets and integrations are per organisation.
- **Demo only**: `DEMO_ROLE_SWITCH` and `DEMO_PUBLIC_LOGIN` allow one-click demo sign-in. The backend disables role switching when `APP_ENV=production`.

## 7. Frontend (`src`)

Next.js 16 App Router with plain JSX, Tailwind 4 and lucide icons. `src/app/(app)` holds the console: Dashboard, Action Center,
Functions, Workflows, Approvals, Exceptions, Analytics, Vendors, Integrations, Policies, Audit and the Builder (a hand-built
canvas). `src/components` has the shared UI kit, workflow graph, approval timeline and audit timeline; `src/lib` has the API
client, formatting and the builder logic, all covered by `node:test` tests. The browser only talks to `/api/*`, which Next
proxies to FastAPI, and `instrumentation.js` starts and supervises the Python process.

## 8. Quality gates

CI runs four jobs: frontend (lint, tests, build), backend (ruff and pytest), backend-postgres (migrations and
Postgres-specific tests, including an index-usage check) and a container build. Backend tests never call the network; the
Olostep and Crustdata clients are exercised with fakes and mocked transports.

## 9. Adding a function

1. In the Builder, publish a spec (steps, conditions, approvers, policies) and set its `function_key`; or
2. in code, create a `WorkflowDefinition`, register `ExceptionSpec`s and add policy rows.

The engine, decision, exception, approval, policy and audit services and the UI (graph, inspector, approval center) are
reused unchanged.

## 10. Demo simulation

`demo_faults` (`erp_timeout`, `vendor_unavailable`) make an adapter fail once per workflow so the
exception engine can be shown. The price anomaly in the primary demo is *not* simulated: it emerges from vendor data
(Bluepeak quotes ₹91,000 against a ₹77,100 historical average, +18%).
