<div align="center">

<img src="public/flowforge-logo.svg" alt="FlowForge logo" width="88">

# FlowForge

**Automate the function. Not just the task.**

[![CI](https://github.com/aayush-as69/FlowForge/actions/workflows/ci.yml/badge.svg)](https://github.com/aayush-as69/FlowForge/actions/workflows/ci.yml)
![Next.js](https://img.shields.io/badge/Next.js-16.4-black?logo=nextdotjs)
![React](https://img.shields.io/badge/React-19.2-61DAFB?logo=react&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind-4.1-38BDF8?logo=tailwindcss&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<img src="public/dashboard-preview-v2.webp" alt="FlowForge dashboard" width="900">

</div>

---

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Scripts and API](#scripts-and-api)
- [Testing and CI](#testing-and-ci)
- [Deployment](#deployment)
- [Project structure](#project-structure)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [License](#license)

## Overview

FlowForge is AI-native automation that takes a whole business function from first input to finished outcome:
**Input → Understand → Plan → Decide → Execute → Verify → Resolve → Outcome**.

AI proposes (it extracts requests, drafts plans, gathers evidence and writes explanations). Deterministic code decides:
auth, RBAC, policies, thresholds, budgets, workflow state and the audit trail are all enforced in Python. Humans step in
only where a policy or the decision engine asks them to.

Five business functions ship today:

| Function | How it is defined | What it does |
|---|---|---|
| **Procurement** | Code (`backend/app/workflows/procurement.py`) | A natural-language request becomes a validated, approved purchase order with a full audit trail |
| **Company Sourcing** | Code (`backend/app/workflows/sourcing.py`) | A request becomes a shortlist of recently funded companies from Crustdata |
| **Expense Approval**, **IT Access Requests**, **Invoice Processing** | Data: published Workflow Builder specs (`DATA_FUNCTIONS` in `backend/app/services/seed.py`) | Run on the same engine with no Python module of their own |

## Features

### Workflow engine
- **Reusable engine** with steps, states (`pending`, `running`, `completed`, `failed`, `waiting_human`, `waiting_external`, `resolved`, `skipped`), conditional skips and persisted context.
- **Rewind, retry and resume.** A background runner executes workflows on a thread pool with renewable, database-backed leases. A sweep every 30 seconds picks up any workflow whose process died, once its two-minute lease has run out.
- **Visual graph and step inspector** to watch each run and inspect every step's inputs and outputs.
- **Workflow Builder:** a visual canvas that defines functions as data. Drafts are editable, published versions are immutable, and publishing requires passing test cases.

### Procurement
- **Natural-language intake:** *"I need a laptop for a new employee joining next Monday. Budget is ₹1,00,000."* becomes a structured request (LLM extraction with a rule-based fallback).
- **Policy validation** from policy rows interpreted at runtime, not hard-coded.
- **A plan per request**, worked out from the live policies, the vendors who can supply it, their prices and the deadline. It names the likely approver and the risks, and decides whether outside price research is worth running. With an LLM key, a model can add notes, risks and an extra check; it cannot remove one.
- **Vendor comparison** with weighted scoring (price, delivery, rating, reliability, warranty, compliance) and price-history anomaly detection.
- **Level 1 / 2 / 3 decisioning** with a full rule trace:
  - **Level 1** `auto_execute`: ordered without a human decision
  - **Level 2** `review`: a human reviews before it proceeds
  - **Level 3** `human_decision`: a human makes the call
- **Budgets that hold under load:** the check and the reservation are one locked operation, made before the order goes out. Cancelling an order gives the money back.
- **Real vendor answers, deliveries and invoices.** After the PO is issued the workflow waits. The vendor confirms, declines or invoices through a private link (no account), or staff enter it for them; the requester or a manager records what arrived. FlowForge never fills these in.
- **Three-way match** of order, delivery and invoice: quantity, condition, unit price and total. A difference goes to a manager, and a corrected invoice reruns the match.

### Market Intelligence (Olostep)
- A `market_check` step uses [Olostep](https://olostep.com)'s Answers API to research the current market price of the item and the vendor's public reputation.
- A price is used only if the cited page is opened and actually contains it. A deterministic benchmark (`MARKET_TOLERANCE_PCT`) compares it with the quote, and a flagged result raises the request to Level 2 with sources shown to the approver.
- Read-only, behind the `market:read` scope, audited and idempotent. Without `OLOSTEP_API_KEY` it is simulated from vendor catalogues and can never change an outcome. See [docs/OLOSTEP.md](docs/OLOSTEP.md).

### Company and people data (Crustdata)
- **`crustdata.find_companies`** finds companies by HQ city, funding round and recency and returns round size, headcount and founders' LinkedIn profiles.
- **Credit budgets enforced before spend:** a per-call ceiling (`CRUSTDATA_MAX_CREDITS_PER_CALL`) and a rolling 24-hour organisation budget (`CRUSTDATA_DAILY_CREDITS`). Over budget stops with `CREDIT_BUDGET_EXCEEDED`.
- **Contact enrichment with a cost preview** (`crustdata.preview_contact_cost`, then `crustdata.enrich_contacts` under the separate `people_data:contacts` scope, only when `approved_credits` covers the worst case).
- **Hiring-activity ranking** (`crustdata.rank_by_hiring`) using count-only job searches.
- **Company Sourcing** runs `find_companies` as a workflow from **Functions → Company Sourcing**.
- Without `CRUSTDATA_API_KEY` the tools return an empty, labelled result and never invent data. See [docs/CRUSTDATA.md](docs/CRUSTDATA.md).

### Exceptions and humans in the loop
- **Exception engine:** detect → classify → retry → auto-resolve → escalate → record → resume.
- **Approval Center:** approve, reject, modify or escalate, with RBAC and separation of duties.
- **Action Center:** one inbox for approvals, exceptions and failed workflows (overdue first).
- **Append-only, hash-chained audit trail** with a verification endpoint.

### Insight
- **Analytics:** automation rate, human intervention, durations, approval latency, failure reasons and estimated savings (assumptions configurable through `ROI_*`).
- **Policy simulator:** replays recorded workflows (or a what-if purchase) through the real policy and decision engines without writing anything.
- **Plain-language explanations** of each run, built only from stored facts.

### Systems of record and email
- ERP, accounting, CRM, HR and document storage are **FlowForge-native systems backed by PostgreSQL** (not connections to SAP, Salesforce or Workday). Writes are keyed by natural identity, so retries never double-post. See [docs/SYSTEMS.md](docs/SYSTEMS.md).
- Email is real through Resend (`RESEND_API_KEY`) or SMTP (`SMTP_HOST`) and simulated and labelled otherwise. Resend sends carry an `Idempotency-Key`; SMTP delivery is at-least-once.

### Security
- bcrypt + JWT cookie sessions, role-based access control (requester, auditor, approver, manager, admin) and database-backed login throttling.
- AI acts only through a registered **tool allow-list**; destructive tools (e.g. `accounting.release_payment`) are never granted.
- A password reset bumps the user's `session_version`, revoking every earlier session.
- Request bodies are capped at 256 KB, cross-origin state-changing requests are rejected, and a per-request nonce CSP is set in `src/proxy.js`.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16.4 (App Router), React 19.2, Tailwind CSS 4.1, lucide-react, plain JavaScript/JSX |
| Backend | Python 3.11, FastAPI 0.165, SQLAlchemy 2.1, Pydantic 2.14, Alembic 1.20, Uvicorn |
| Auth | bcrypt 5, PyJWT 2.15 |
| Database | PostgreSQL 16 (SQLite fallback for local development and tests) |
| AI | Any OpenAI-compatible endpoint (optional; rule-based fallback without a key) |
| External services (optional) | Olostep (web research), Crustdata (company/people data), Resend or SMTP (email) |
| Tooling | ESLint 9, Node's built-in test runner with jsdom + Testing Library, pytest, Ruff |
| Runtime | Node.js >= 20.9 (Docker image uses Node 22), Docker, Render Blueprint |

## Architecture

A single Next.js process serves the UI and `/api/health`, proxies every other `/api/*` call to FastAPI, and
(through `src/instrumentation.js`) starts and supervises the Python backend. Set `FLOWFORGE_API_URL` to run the API
as a separate service instead.

```mermaid
flowchart TB
    WEB("Next.js 16 console<br/>Dashboard · Action Center · Workflows · Approvals · Builder · Analytics")

    subgraph API["FastAPI backend"]
        direction TB
        subgraph FN["Business functions"]
            direction LR
            F1("Procurement<br/>12-step workflow") ~~~ F2("Company Sourcing<br/>funded companies") ~~~ F3("Expense · IT · Invoice<br/>built as data")
        end
        subgraph RUN["Workflow runtime"]
            direction LR
            R1("Engine<br/>retry · resume") ~~~ R2("Runner<br/>background jobs") ~~~ R3("Exceptions<br/>resolve · escalate") ~~~ R4("Approvals<br/>RBAC")
        end
        subgraph DEC["Deterministic decisions"]
            direction LR
            D1("Policies<br/>rules as data") ~~~ D2("Vendor scoring") ~~~ D3("Market benchmark") ~~~ D4("Decision<br/>Level 1 · 2 · 3")
        end
        FN ~~~ RUN ~~~ DEC
    end

    TOOLS{{"Guarded tool layer<br/>allow-list · scope · idempotency · credit budget · audit"}}

    subgraph EXT["Adapters"]
        direction LR
        A1("Olostep") ~~~ A2("Crustdata") ~~~ A3("Email<br/>Resend or SMTP") ~~~ A4("ERP · CRM · HR<br/>native, in PostgreSQL")
    end

    DB[("PostgreSQL<br/>workflows · approvals · policies · audit")]

    WEB -- "/api" --> API
    API == "every external action" ==> TOOLS
    TOOLS --> EXT
    API -- "state + audit" --> DB
```

### How a procurement request flows

```mermaid
flowchart LR
    IN(["Request<br/>text or form"]) --> U["Understand<br/>extract + validate"]
    U --> V["Policy check"] --> C["Vendor evaluation"] --> M["Market check<br/>Olostep, best effort"]
    M --> D{{"Decision<br/>facts + rule trace"}}
    D -- "Level 2 / 3" --> H(["Human approval"])
    D -- "Level 1" --> X["Purchase order"]
    H -- "approved" --> X
    X --> E["ERP update"] --> F(["Vendor confirms<br/>date or declines"]) --> VF(["Delivery + invoice<br/>three-way match"]) --> OUT(["Complete<br/>full audit trail"])
    X -. "failure" .-> EX["Exception engine"]
    EX -. "resume" .-> X
```

### Every tool call goes through the same guard

An agent never calls an external system directly. The tool layer (`backend/app/agents/tools.py`) checks, in order:

| # | Check | If it fails |
|:-:|---|---|
| 1 | The tool is registered and **allowed in this step** | blocked, `tool.blocked` audited |
| 2 | Its **scope** was granted to the agent (`market:read`, `people_data:read`, `people_data:contacts`, …) | blocked, audited |
| 3 | It is not **destructive** without explicit human authorisation | blocked, audited |
| 4 | The **idempotency key** (workflow + step + tool + arguments) has no completed result yet | the stored result is replayed; nothing is spent twice |
| 5 | The **credit budget** has room (paid calls such as Crustdata) | `CREDIT_BUDGET_EXCEEDED`, nothing spent |
| 6 | The adapter runs and the result is stored | a provider error becomes a normal workflow exception |
| 7 | An **audit event** is written with input, output, duration and credits used | – |

**Design principles**
- **AI proposes, deterministic code decides.**
- **Works without an LLM key:** extraction falls back to a rule-based parser and says so (`extraction_engine = heuristic`).
- **Adding a function is data, not a rewrite:** publish a Builder spec, or define a `WorkflowDefinition`, register `ExceptionSpec`s and add policy rows.
- **Budgets and scopes are enforced before spend.**

The full package map is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (with [docs/assets/architecture.svg](docs/assets/architecture.svg)).

## Getting started

### Prerequisites

- Node.js >= 20.9 and npm
- **Either** Docker with Compose (recommended) **or** Python 3.11 and a PostgreSQL 16 server

### Option A: Docker Compose (local development)

```bash
git clone https://github.com/aayush-as69/FlowForge.git
cd FlowForge

cp .env.example .env
# Edit .env: set a unique POSTGRES_PASSWORD, SECRET_KEY (32+ characters) and DEMO_PASSWORD.
# Compose builds DATABASE_URL for the app container from the POSTGRES_* values.
# Generate a key: python -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose up
```

Compose starts PostgreSQL 16 and an app container that runs `npm ci && npm run build && npm run start`. The backend
also reads the repository's `.env` file directly, so every variable in it applies. Open <http://localhost:3000>.

> `docker-compose.yml` is a development convenience (it bind-mounts the source and builds at startup). Use the
> `Dockerfile` for production.

### Option B: without Docker

```bash
npm install
cp .env.example .env        # point DATABASE_URL at your PostgreSQL; set SECRET_KEY and DEMO_PASSWORD
npm run dev
```

On first start the Next.js process installs the backend's Python dependencies into `backend/.pylibs`
(`pip install --target`) and launches `backend/run.py` on port `FLOWFORGE_API_PORT` (default `8000`). Use
`PYTHON_BIN` if your Python 3.11 interpreter is not `python3`. If `DATABASE_URL` is unset the backend falls back to a
local SQLite file (`backend/flowforge.db`). In development, tables are created automatically on start-up.

### Demo accounts

Created only when `FF_SEED=1` and `DEMO_PASSWORD` is set (the `.env.example` defaults enable seeding). The password is
whatever you set as `DEMO_PASSWORD`.

| Role | Email |
|---|---|
| Admin | `admin@flowforge.demo` |
| Manager | `manager@flowforge.demo` |
| Approver | `approver@flowforge.demo` |
| Requester | `requester@flowforge.demo` |
| Auditor | `auditor@flowforge.demo` |

## Configuration

All settings are environment variables, read in `backend/app/core/config.py` (and from a root `.env` file for local
runs). Start from [`.env.example`](.env.example).

<details>
<summary><b>Core</b></summary>

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./flowforge.db` | PostgreSQL connection string (`postgres://` and `postgresql://` are both accepted). Required in production |
| `SECRET_KEY` | generated in dev | Session signing key, 32+ characters. Required when `APP_ENV=production`. In development a key is generated into `backend/.secret_key`; inside a container that file is lost on replacement, so set it explicitly |
| `APP_ENV` | `development` | `development` or `production` |
| `COOKIE_SECURE` | `1` in production, else `0` | Secure cookies; must be `1` in production |
| `SESSION_HOURS` | `12` | Lifetime of a remembered session (non-remembered logins are capped at 8 h) |
| `BCRYPT_ROUNDS` | `12` | bcrypt cost factor |
| `TRUSTED_PROXY_HOPS` | `0` | Trusted load balancers appending to `X-Forwarded-For` (Render: `1`). Used only for the per-IP login throttle |
| `RATE_LIMIT_PER_MIN` / `RATE_LIMIT_WRITES_PER_MIN` | `600` / `120` | Per-user, per-process request budget for signed-in traffic (reads / writes). `0` disables |
| `API_METRIC_RETENTION_DAYS` | `90` (min 7) | Retention for stored API metrics |
| `FLOWFORGE_API_URL` | – | Set on the Next.js service when FastAPI runs separately; stops Next.js from starting its own Python process |
| `FLOWFORGE_API_PORT` / `FLOWFORGE_API_HOST` | `8000` / `0.0.0.0` | Port and bind address of the colocated API |
| `PYTHON_BIN` | `python3` | Interpreter Next.js uses to start the backend |

</details>

<details>
<summary><b>Demo and seeding</b></summary>

| Variable | Default | Description |
|---|---|---|
| `FF_SEED` | `0` | `1` seeds demo data. Forbidden when `APP_ENV=production` |
| `DEMO_PASSWORD` | – | Password for the seeded demo accounts; required when `FF_SEED=1` |
| `FF_DEMO_MODE` | `1` dev / `0` production | Enables scripted demo scenarios with fault injection (`demo:run` permission) |
| `DEMO_ROLE_SWITCH` | off | `1` enables one-click login and role switching for the five seeded roles. **Anyone with the URL can act as any role. Isolated demos only.** Always disabled when `APP_ENV=production` |
| `DEMO_PUBLIC_LOGIN` | off | `1` adds a **Try the demo** button that signs anyone in as a manager (`DEMO_PUBLIC_EMAIL`, default `demo@flowforge.demo`). Turn it off afterwards |
| `DEMO_SESSION_HOURS` | `1` | Lifetime of a demo session |
| `FF_STEP_DELAY` / `FF_RETRY_BACKOFF` | `0.9` / `0.8` | Pause in seconds between workflow steps (makes runs watchable), and the retry backoff in seconds per attempt |
| `FF_SYNC_RUNNER` | `0` | `1` runs workflows synchronously instead of on the background pool |

</details>

<details>
<summary><b>Email and password reset</b></summary>

| Variable | Default | Description |
|---|---|---|
| `RESEND_API_KEY` / `RESEND_FROM` | – | Real email over HTTPS through [Resend](https://resend.com); preferred over SMTP. `RESEND_FROM` must be on a verified domain (`name@domain` or `Name <name@domain>`) |
| `RESEND_TIMEOUT` / `RESEND_BASE_URL` | `15` / `https://api.resend.com` | Request timeout (s) and API endpoint |
| `SMTP_HOST` / `SMTP_PORT` | – / `587` | Real email over SMTP. Leave this and `RESEND_API_KEY` empty to stay simulated |
| `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | – | SMTP login and From address |
| `SMTP_STARTTLS` / `SMTP_TIMEOUT` | `1` / `10` | STARTTLS and connection timeout (s) |
| `SMTP_REDIRECT_TO` | – | Sandbox: deliver every message to one inbox, real recipient in the subject |
| `APP_URL` | `RENDER_EXTERNAL_URL` | Public base URL for password-reset links and the vendor link in purchase-order emails. Reset is offered only when this **and** an email provider are set |
| `PASSWORD_RESET_MINUTES` | `30` | Reset link lifetime (single use) |
| `FORGOT_IP_LIMIT` / `FORGOT_GLOBAL_LIMIT` | `10` / `200` | Reset requests per hour, per client address and overall |

</details>

<details>
<summary><b>AI and integrations</b></summary>

| Variable | Default | Description |
|---|---|---|
| `LLM_API_KEY` | – | Omit to use the heuristic extractor (`OPENAI_API_KEY` is also accepted) |
| `LLM_BASE_URL` / `LLM_MODEL` | `https://api.openai.com/v1` / `gpt-4o-mini` | OpenAI-compatible endpoint and model |
| `LLM_TIMEOUT` | `12` | LLM request timeout (s) |
| `OLOSTEP_API_KEY` | – | Makes Market Intelligence live; empty keeps it simulated |
| `OLOSTEP_BASE_URL` / `OLOSTEP_TIMEOUT` | `https://api.olostep.com` / `45` | Endpoint and per-request timeout (s) |
| `MARKET_TOLERANCE_PCT` | `25` | A vendor price this far above or below the researched market price is flagged |
| `CRUSTDATA_API_KEY` | – | Makes the Crustdata tools live; empty means no data and no spend |
| `CRUSTDATA_MAX_CREDITS_PER_CALL` / `CRUSTDATA_DAILY_CREDITS` | `10` / `100` | Per-call ceiling and rolling 24-hour organisation budget |
| `CRUSTDATA_BASE_URL` / `CRUSTDATA_TIMEOUT` | `https://api.crustdata.com` / `60` | Endpoint and per-request timeout (s) |
| `ROI_CURRENCY` / `ROI_MANUAL_MINUTES` / `ROI_HOURLY_COST` / `ROI_HUMAN_REVIEW_MINUTES` / `ROI_LLM_CALL_COST` / `ROI_TOOL_CALL_COST` | `INR` / `45` / `600` / `8` / `1.5` / `0.2` | Assumptions behind the estimated cost and savings figures (estimates, not accounting) |

</details>

<details>
<summary><b>Bootstrap, Docker Compose and tests</b></summary>

| Variable | Used by | Description |
|---|---|---|
| `FLOWFORGE_ADMIN_EMAIL` / `FLOWFORGE_ADMIN_PASSWORD` (14+ chars) / `FLOWFORGE_ADMIN_NAME` / `FLOWFORGE_ORG_NAME` | `backend/create_admin.py`, `scripts/render-start.sh` | Creates the first tenant administrator. Remove after the first deploy |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_PORT` | `docker-compose.yml` | Local database container settings |
| `TEST_DATABASE_URL` | backend tests | Run the backend suite against PostgreSQL instead of SQLite |

</details>

## Scripts and API

| Command | What it does |
|---|---|
| `npm run dev` | Next.js dev server (also starts the Python backend) |
| `npm run build` / `npm start` | Production build / serve |
| `npm run lint` | ESLint |
| `npm test` | Frontend tests (helpers, components and pages against a stubbed API) |
| `cd backend && PYTHONPATH=. python -m pytest tests -q` | Backend tests (install `backend/requirements-dev.txt` first) |
| `cd backend && ruff check .` | Backend lint |
| `cd backend && python scripts/sf_ai_series_a.py --dry-run` | Crustdata company-search CLI (see [docs/CRUSTDATA.md](docs/CRUSTDATA.md)) |
| `python scripts/make_release.py` | Build a clean source zip (refuses to include secrets, databases or build output) |

The REST API lives under `/api` (auth, requests, workflows, approvals, exceptions, action center, analytics, policies,
vendors, integrations, audit, dashboard, functions and the workflow builder). Interactive OpenAPI docs are served at
`/api/docs` in development only. The full route and permission table is in [docs/API.md](docs/API.md).

## Testing and CI

```bash
npm test                                                     # frontend
cd backend && pip install -r requirements-dev.txt
PYTHONPATH=. python -m pytest tests -q                       # backend on SQLite
TEST_DATABASE_URL=postgresql://... PYTHONPATH=. python -m pytest tests -q   # backend on PostgreSQL
```

Backend tests never call the network; the Olostep, Crustdata and email clients are exercised with fakes and mocked
transports. [GitHub Actions](.github/workflows/ci.yml) runs on every push to `main` and every pull request:

| Job | Steps |
|---|---|
| `frontend` | `npm ci`, lint, tests, production build (Node 22) |
| `backend` | Ruff and pytest on SQLite (Python 3.11) |
| `backend-postgres` | The backend suite against a PostgreSQL 16 service |
| `container` | Builds the production image and smoke-tests migrate, start, `/api/health` and login |

## Deployment

### Render (Blueprint)

[`render.yaml`](render.yaml) defines a managed PostgreSQL database (`flowforge-db`) and one Docker web service
(`flowforge`) with health check `/api/health`. In Render choose **New → Blueprint**, select this repository and fill in
`FLOWFORGE_ADMIN_EMAIL`, `FLOWFORGE_ADMIN_PASSWORD` (14+ characters) and `FLOWFORGE_ORG_NAME`. `SECRET_KEY` is generated
and `DATABASE_URL` is wired automatically. On every start [`scripts/render-start.sh`](scripts/render-start.sh) runs
`alembic upgrade head`, creates the first administrator if needed, then serves the app. Remove the `FLOWFORGE_ADMIN_*`
variables after the first successful deploy. Both resources use the free plan by default.

### Any container host

1. Set `APP_ENV=production`, `COOKIE_SECURE=1`, a unique `SECRET_KEY` (32+ characters), a managed PostgreSQL `DATABASE_URL` and `FF_SEED=0`.
2. Build the image from the [`Dockerfile`](Dockerfile) (Python 3.11 + Node 22, runs as a non-root user, health check on `/api/health`).
3. Apply migrations and create the first administrator, either with `sh scripts/render-start.sh` as the container command or manually:

   ```bash
   cd backend && PYTHONPATH=.pylibs python -m alembic upgrade head
   FLOWFORGE_ADMIN_EMAIL=admin@example.com \
   FLOWFORGE_ADMIN_PASSWORD='a-unique-password-of-at-least-14-characters' \
   FLOWFORGE_ADMIN_NAME='Platform Administrator' \
   FLOWFORGE_ORG_NAME='Your Organization' \
   PYTHONPATH=.pylibs python create_admin.py
   ```

4. Never expose PostgreSQL publicly and use managed backups.

To run the frontend and API separately (for example Next.js on Vercel and FastAPI on a Python host), set
`FLOWFORGE_API_URL` on the Next.js deployment. Details, schema-change rules and operational notes are in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Project structure

```
FlowForge/
├── backend/
│   ├── alembic/              # migrations 0001–0007
│   ├── app/
│   │   ├── agents/           # extraction, planner, explanations, tool registry
│   │   ├── api/              # FastAPI routers
│   │   ├── core/             # config, database, security
│   │   ├── decisions/        # Level 1/2/3 decision engine
│   │   ├── exceptions/       # exception engine
│   │   ├── integrations/     # native systems, Olostep, Crustdata, email
│   │   ├── models/           # SQLAlchemy entities
│   │   ├── schemas/          # Pydantic schemas
│   │   ├── services/         # builder, runner, policies, analytics, audit, seed, …
│   │   ├── workflows/        # engine, procurement, sourcing, registry
│   │   └── main.py
│   ├── scripts/              # sf_ai_series_a.py (Crustdata CLI)
│   ├── evals/                # offline eval suite and CI gate
│   ├── tests/                # pytest suite
│   ├── create_admin.py       # first-admin bootstrap
│   └── run.py                # Uvicorn entry point
├── database/README.md        # schema notes
├── docs/                     # API, architecture, deployment, systems, integrations
├── public/                   # logos and preview image
├── scripts/                  # render-start.sh, make_release.py
├── src/
│   ├── app/                  # App Router pages: (app) console, login, password reset, /api/health
│   ├── components/           # UI kit, workflow graph, approvals, builder canvas
│   ├── lib/                  # API client, builder logic, helpers (with *.test.mjs)
│   ├── test/                 # node:test setup and stubs
│   ├── instrumentation.js    # starts the Python backend
│   └── proxy.js              # per-request CSP
├── Dockerfile                # production image
├── docker-compose.yml        # local development stack
├── render.yaml               # Render Blueprint
└── .github/workflows/ci.yml
```

## Documentation

| Document | Contents |
|---|---|
| [docs/API.md](docs/API.md) | Every route, its permission and behaviour |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Request lifecycle, backend packages, tool layer, data and security |
| [docs/SYSTEMS.md](docs/SYSTEMS.md) | Native systems of record and email delivery |
| [docs/OLOSTEP.md](docs/OLOSTEP.md) | Market intelligence integration |
| [docs/CRUSTDATA.md](docs/CRUSTDATA.md) | Company, people and hiring data integration |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Production configuration, Render, migrations, operations |
| [docs/RELIABILITY.md](docs/RELIABILITY.md) | Limits, retries, idempotency, untrusted content, traces and the eval gate |
| [database/README.md](database/README.md) | Tables and schema |

## Contributing

Contributions are welcome. Before opening a pull request run `npm run lint`, `npm test`, `cd backend && ruff check .`,
the backend tests and the evals (`cd backend && PYTHONPATH=. python -m evals.runner --suite all --min-pass 0.95`). CI runs those, the backend suite again on PostgreSQL, and a production image build with a smoke
test.

## License

Released under the [MIT License](LICENSE).
