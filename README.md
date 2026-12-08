<div align="center">

# ⚒️ FlowForge

### Automate the function. Not just the task.

AI-native automation that takes a whole business function from first input to finished outcome: **Input → Understand → Plan → Decide → Execute → Verify → Resolve → Outcome**. Five functions ship: **Procurement** (code: a natural-language request becomes a validated, approved purchase order with a full audit trail), **Company Sourcing** (code: a request becomes a shortlist of recently funded companies from Crustdata) and **Expense Approval**, **IT Access Requests** and **Invoice Processing** (pure data: published Workflow Builder specs, with no Python module).

[![CI](https://github.com/aayush-as69/FlowForge/actions/workflows/ci.yml/badge.svg)](https://github.com/aayush-as69/FlowForge/actions/workflows/ci.yml)
![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=nextdotjs)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.11-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind-4-38BDF8?logo=tailwindcss&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

---

## ✨ Features

### 🔄 Workflow engine
- **Reusable engine** – steps, states (`pending`, `running`, `completed`, `failed`, `waiting_human`, `resolved`, `skipped`), conditional skips and persisted context
- **Rewind, retry and resume** – interrupted workflows pick up where they left off after a restart
- **Visual graph & step inspector** – watch each run progress and inspect every step's inputs and outputs
- **Console pages** – Dashboard, Action Center, Functions, Workflows, Approval Center, Exceptions, Analytics, Vendors, Integrations, Policies, Audit Trail and the Workflow Builder (a visual canvas for defining functions as data)

### 🛒 Procurement (MVP function)
- **Natural-language intake** – *"I need a laptop for a new employee joining next Monday. Budget is ₹1,00,000."* becomes a structured request
- **Policy validation** – policy rows are interpreted at runtime, not hard-coded
- **Vendor comparison** – quotes are compared against history to surface price anomalies
- **Level 1 / 2 / 3 decisioning** – autonomy level chosen from facts, policy report and configurable thresholds, with a full rule trace:
  - **Level 1** `auto_execute` – proceeds without human involvement
  - **Level 2** `review` – a human reviews before it proceeds
  - **Level 3** `human_decision` – a human makes the call

### 🌐 Market Intelligence agent (Olostep)
- **Live web research** – after vendors are compared, a `market_check` step uses [Olostep](https://olostep.com)'s Answers API to research the current market price of the requested item and the selected vendor's public reputation
- **AI gathers evidence, code decides** – a price is only used if the cited page itself is opened and contains it (figures not found on any checked page are discarded, and ambiguous amounts are rejected); a deterministic benchmark (`MARKET_TOLERANCE_PCT`) compares them with the vendor's quote, and a flagged result raises the request to Level 2 review with the sources shown to the approver
- **Safe by design** – read-only tools behind the existing allow-list (`market:read`), every call audited and idempotent, and if research is unavailable the workflow carries on. Without `OLOSTEP_API_KEY` the adapter is simulated from vendor catalogues and can never change an outcome
- Full guide: [docs/OLOSTEP.md](docs/OLOSTEP.md)

### 🧲 Crustdata company search tool
- **`crustdata.find_companies`** – an agent tool that finds companies by HQ city, funding round and recency (for example AI startups in San Francisco with a Series A in the last 12 months) and returns round size, headcount and founders' LinkedIn profiles, using a typed [Crustdata](https://docs.crustdata.com) client with retry and rate-limit handling
- **Credit budget enforced** – every call has a per-call credit ceiling (`CRUSTDATA_MAX_CREDITS_PER_CALL`) and the organisation has a rolling 24-hour budget (`CRUSTDATA_DAILY_CREDITS`). Both are checked before anything is spent, and the call stops with `CREDIT_BUDGET_EXCEEDED` rather than overrun
- **Audited like every tool** – scope `people_data:read` (not granted to the procurement agent unless a workflow opts in), idempotent replay with no second spend, and a `tool.crustdata.find_companies` audit event that records `credits_used`. Without `CRUSTDATA_API_KEY` it returns an empty, labelled result and never invents companies
- **Contact enrichment with a cost preview** – `crustdata.preview_contact_cost` prices work emails / phones for chosen people (worst case, nothing called, nothing spent); `crustdata.enrich_contacts` (separate scope `people_data:contacts`) only runs when `approved_credits` covers that worst case and the organisation's daily budget has room, and unmatched people are free. CLI: `python backend/scripts/sf_ai_series_a.py --contacts` shows the price, `--approve-credits N` fetches
- **Hiring-activity ranking** – `crustdata.rank_by_hiring` orders companies by job listings added in the latest window against the window before it (up / down / new), using one count-only `/job/search` `group_by` per 500 companies, so no listing rows are fetched. A count of 0 means no indexed postings, not that a company isn't hiring. CLI: `python backend/scripts/sf_ai_series_a.py --hiring`
- **Company Sourcing function** – **Functions → Company Sourcing** runs `crustdata.find_companies` as a workflow, with the shortlist, credits used and audit trail on the run page
- Full guide: [docs/CRUSTDATA.md](docs/CRUSTDATA.md)

### 🧯 Exceptions & humans in the loop
- **Exception engine** – detect → classify → retry → auto-resolve → escalate to a human → record → resume
- **Approval center** – approve, reject, modify or escalate, with RBAC and separation of duties
- **Append-only audit trail** – every important action is recorded

### 🔐 Security
- bcrypt + JWT sessions, role-based access control, database-backed login throttling
- AI can only act through a registered **tool allow-list**; destructive tools (e.g. `accounting.release_payment`) are never granted
- A password reset bumps the user's `session_version`, so every earlier session is rejected immediately
- Request bodies are capped at 256 KB by counting streamed bytes, and stale login-throttle rows are purged with the other retention sweeps

### 📬 Email delivery
Email is real through Resend (`RESEND_API_KEY`) or SMTP (`SMTP_HOST`), and simulated and labelled otherwise. Resend sends carry an `Idempotency-Key`, so a retry within 24 hours is deduplicated. SMTP has no idempotency keys, so delivery is *at-least-once*: a crash after the server accepts a message and before the run is marked complete can send it twice. Details in [docs/SYSTEMS.md](docs/SYSTEMS.md#email).

---

## 🏗️ Architecture

```mermaid
---
config:
  theme: base
  fontFamily: "Segoe UI, Helvetica, Arial, sans-serif"
  themeVariables:
    fontFamily: "Segoe UI, Helvetica, Arial, sans-serif"
    lineColor: "#8b98c9"
    primaryTextColor: "#f8fafc"
    titleColor: "#8b98c9"
    edgeLabelBackground: "#312e81"
  flowchart:
    curve: basis
    nodeSpacing: 18
    rankSpacing: 30
    subGraphTitleMargin:
      top: 6
      bottom: 14
---
flowchart TB
    WEB("🖥️ <b>Next.js 16 console</b><br/>Dashboard · Action Center · Workflows · Approvals · Builder · Analytics"):::web

    subgraph API["⚙️ FastAPI backend"]
        direction TB
        subgraph FN["Business functions"]
            direction LR
            F1("🛒 <b>Procurement</b><br/>12-step workflow"):::fn ~~~ F2("🧲 <b>Company Sourcing</b><br/>funded companies"):::fn ~~~ F3("🧩 <b>Expense · IT · Invoice</b><br/>built as data"):::fn
        end
        subgraph RUN["Workflow runtime"]
            direction LR
            R1("🔄 <b>Engine</b><br/>retry · resume"):::run ~~~ R2("⏱️ <b>Runner</b><br/>background jobs"):::run ~~~ R3("🧯 <b>Exceptions</b><br/>resolve · escalate"):::run ~~~ R4("👤 <b>Approvals</b><br/>RBAC"):::run
        end
        subgraph DEC["Deterministic decisions"]
            direction LR
            D1("📜 <b>Policies</b><br/>rules as data"):::code ~~~ D2("⚖️ <b>Vendor scoring</b><br/>weighted"):::code ~~~ D3("🌐 <b>Market benchmark</b><br/>above or below"):::code ~~~ D4("🚦 <b>Decision</b><br/>Level 1 · 2 · 3"):::code
        end
        subgraph INS["Understand and explain"]
            direction LR
            I1("🤖 <b>Agents</b><br/>LLM optional"):::ai ~~~ I2("💬 <b>Explanations</b><br/>from facts"):::code ~~~ I3("📊 <b>Analytics</b><br/>and simulator"):::code ~~~ I4("🧾 <b>Audit trail</b><br/>hash-chained"):::code
        end
        FN ~~~ RUN ~~~ DEC ~~~ INS
    end

    TOOLS{{"🛡️ <b>Guarded tool layer</b><br/>allow-list · scope · idempotency · credit budget · audit"}}:::guard

    subgraph EXT["Adapters"]
        direction LR
        A1("🔎 <b>Olostep</b><br/>market research"):::ext ~~~ A2("🏢 <b>Crustdata</b><br/>company data"):::ext ~~~ A3("📬 <b>Email</b><br/>Resend or SMTP"):::ext ~~~ A4("🗂️ <b>ERP · CRM · HR</b><br/>stored in PostgreSQL"):::native
    end

    DB[("🐘 <b>PostgreSQL</b><br/>workflows · approvals · policies · audit")]:::db

    WEB -- "/api" --> API
    API == "every external action" ==> TOOLS
    TOOLS --> EXT
    API -- "state + audit" --> DB

    classDef web fill:#312e81,stroke:#818cf8,color:#eef2ff,stroke-width:2px
    classDef fn fill:#4c1d95,stroke:#a78bfa,color:#f5f3ff
    classDef run fill:#0c4a6e,stroke:#38bdf8,color:#f0f9ff
    classDef code fill:#134e4a,stroke:#2dd4bf,color:#f0fdfa
    classDef ai fill:#78350f,stroke:#fbbf24,color:#fffbeb
    classDef guard fill:#7c2d12,stroke:#fb923c,color:#fff7ed,stroke-width:3px
    classDef ext fill:#064e3b,stroke:#34d399,color:#ecfdf5
    classDef native fill:#334155,stroke:#94a3b8,color:#f8fafc
    classDef db fill:#1e3a8a,stroke:#60a5fa,color:#eff6ff,stroke-width:2px

    style API fill:none,stroke:#2dd4bf,stroke-width:2px
    style EXT fill:none,stroke:#34d399,stroke-dasharray:5 5
    style FN fill:none,stroke:#8b98c9,stroke-dasharray:3 3
    style RUN fill:none,stroke:#8b98c9,stroke-dasharray:3 3
    style DEC fill:none,stroke:#8b98c9,stroke-dasharray:3 3
    style INS fill:none,stroke:#8b98c9,stroke-dasharray:3 3
```

<sub>🟪 console and functions &nbsp;·&nbsp; 🟦 runtime and data &nbsp;·&nbsp; 🟩 deterministic code and adapters &nbsp;·&nbsp; 🟨 AI &nbsp;·&nbsp; 🟧 guard</sub>

### How a procurement request flows

<sub>🟧 AI proposes &nbsp;·&nbsp; 🟩 deterministic code decides &nbsp;·&nbsp; 🟪 input / outcome &nbsp;·&nbsp; 🩷 a person &nbsp;·&nbsp; 🟥 failure handling</sub>

```mermaid
flowchart TB
    subgraph R1["Gather the facts"]
    direction LR
    IN(["💬 Request<br/>text or form"]):::io --> U["Understand<br/>extract + validate"]:::ai
    U --> V["Policy check<br/>rules as data"]:::code
    V --> C["Vendor evaluation<br/>scoring + price history"]:::code
    C --> M["Market check<br/>Olostep, best effort"]:::ai
    end
    R1 --> D{{"Decision<br/>from facts + rule trace"}}:::code
    D -- "Level 2 / 3" --> H(["👤 Human approval<br/>RBAC · separation of duties"]):::human
    subgraph R2["Carry it out"]
    direction LR
    X["Purchase order<br/>availability · budget"]:::code --> E["ERP update<br/>post + commit spend"]:::code
    E --> F["Fulfillment<br/>vendor · email"]:::code
    F --> VF["Verification"]:::code --> OUT(["✅ Complete<br/>full audit trail"]):::io
    end
    D -- "Level 1" --> R2
    H -- "approved" --> R2
    R2 -. "failure" .-> EX["Exception engine<br/>retry · resolve · escalate"]:::warn
    EX -. "resume" .-> R2

    style R1 fill:none,stroke:#8b98c9,stroke-dasharray:4 4,color:#8b98c9
    style R2 fill:none,stroke:#8b98c9,stroke-dasharray:4 4,color:#8b98c9
    linkStyle default stroke:#8b98c9,stroke-width:2px
    classDef io fill:#1e1b4b,stroke:#7c5cff,color:#fff,stroke-width:2px
    classDef ai fill:#3b2a07,stroke:#f59e0b,color:#ffe9b8,stroke-width:2px
    classDef code fill:#052e2b,stroke:#22d3c5,color:#d1fffa,stroke-width:2px
    classDef human fill:#3b1030,stroke:#f472b6,color:#ffe0f1,stroke-width:2px
    classDef warn fill:#3b1111,stroke:#f87171,color:#ffe0e0,stroke-width:2px
```

### Every tool call goes through the same guard

An agent never calls an external system directly. The tool layer (`backend/app/agents/tools.py`) checks, in order:

| # | Check | If it fails |
|:-:|---|---|
| 1 | The tool is registered and **allowed in this step** | blocked, `tool.blocked` audited |
| 2 | Its **scope** was granted to the agent (`market:read`, `people_data:read`, `people_data:contacts`, …) | blocked, audited |
| 3 | It is not **destructive** without explicit human authorisation (`accounting.release_payment` is never granted) | blocked, audited |
| 4 | The **idempotency key** (workflow + step + tool + arguments) has no completed result yet | the stored result is replayed, nothing is spent twice |
| 5 | The **credit budget** has room, per call and per organisation per day (paid calls such as Crustdata) | `CREDIT_BUDGET_EXCEEDED`, nothing spent |
| 6 | The adapter runs and the result is stored | a provider error becomes a normal workflow exception |
| 7 | An **audit event** is written with the input, output, duration and credits used | – |

### Layers

| Layer | Location | Notes |
|---|---|---|
| **Workflow engine** | `backend/app/workflows/engine.py` | Generic: steps, states, conditions, approvals, rewind, retry, resume |
| **Procurement** | `backend/app/workflows/procurement.py` | The *only* procurement-specific code: handlers, exception specs, resolvers |
| **Expense Approval, IT Access, Invoice Processing** | `backend/app/services/seed.py` (`DATA_FUNCTIONS`) | Functions with no code of their own: a function row plus a published builder spec (`spec.function_key`). Add another by adding a template and one line |
| **Workflow Builder** | `backend/app/services/builder.py`, `builder_templates.py` | Turns a published spec into a runnable workflow |
| **Company Sourcing** | `backend/app/workflows/sourcing.py` | Two steps: read the request, then find companies through Crustdata |
| **Background runner** | `backend/app/services/runner.py` | Runs workflows on a thread pool with renewable database leases |
| **Vendor scoring** | `backend/app/services/vendor_scoring.py` | Weighted comparison on price, delivery, rating, reliability, warranty and compliance |
| **Approvals and Action Center** | `backend/app/services/approvals.py`, `api/action_center.py` | Approval actions, and one inbox for everything waiting on a person |
| **Explanations and audit** | `backend/app/services/explain_workflow.py`, `audit.py` | Plain-language explanation from recorded facts; hash-chained audit events |
| **Analytics and simulator** | `backend/app/services/analytics.py`, `policy_simulator.py` | Estimated savings from recorded activity; replays policy changes on past runs without writing |
| **Policy engine** | `backend/app/services/policy_engine.py` | Pure functions over policy rows (`rule_type` + params) |
| **Decisions** | `backend/app/decisions` | Level 1/2/3 autonomy with rule trace |
| **Exceptions** | `backend/app/exceptions` | Detect, classify, retry, resolve, escalate |
| **Market intelligence** | `backend/app/integrations/olostep.py`, `services/market_benchmark.py` | Olostep client, benchmark logic and the `market_check` step in `workflows/procurement.py` |
| **Agents** | `backend/app/agents` | Extraction (LLM + deterministic fallback), planner, explanations, tool registry. Every tool call is checked for allow-list, scope and destructiveness, deduplicated by an idempotency key and audited |
| **People and company data** | `backend/app/integrations/crustdata.py`, `services/crustdata_*.py` | Crustdata client, lead finder, contact enrichment with a cost preview, hiring ranking, all credit-budgeted |
| **Systems of record** | `backend/app/integrations/native.py` | ERP, accounting, CRM, HR, vendor orders and document storage are **live FlowForge-native systems** backed by PostgreSQL: a PO posted to the ERP is a row, a commitment lowers its cost centre's budget, a stored document can be read back. Writes are keyed by their natural identity, so retries never double-post. See [docs/SYSTEMS.md](docs/SYSTEMS.md) |
| **Integrations** | `backend/app/integrations` | Email sends real mail through Resend over HTTPS (`RESEND_API_KEY`) or SMTP (`SMTP_HOST`), market intelligence is live with `OLOSTEP_API_KEY`, and people data is live with `CRUSTDATA_API_KEY`. Without a key each of those three stays simulated and is labelled so |
| **API** | `backend/app/api` | REST handlers: auth, requests, workflows, approvals, exceptions, admin |
| **UI** | `src/app`, `src/components` | Next.js App Router + Tailwind, plain JavaScript/JSX |

**Design principles**
- **AI proposes, deterministic code decides.** Extraction, plans and explanations come from AI; auth, RBAC, policies, thresholds, state and audit are enforced in Python.
- **Works without an LLM key** – extraction falls back to a rule-based parser and says so (`extraction_engine = heuristic`).
- **Adding a function is data, not a rewrite** – publish a Builder spec, or define a `WorkflowDefinition`, register `ExceptionSpec`s and add policy rows; the engine, approvals, audit and UI are reused unchanged.
- **Budgets and scopes are enforced before spend** – paid third-party calls (Crustdata) are capped per call and per organisation per day, and scopes are not granted to an agent unless a workflow grants them.

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/OLOSTEP.md](docs/OLOSTEP.md) and [docs/CRUSTDATA.md](docs/CRUSTDATA.md).

---

## 🚀 Getting started

**Prerequisites:** Docker with Compose, and Node.js ≥ 20.9.

```bash
git clone https://github.com/aayush-as69/FlowForge.git
cd FlowForge
npm install

cp .env.example .env
# Set unique POSTGRES_PASSWORD, SECRET_KEY and DEMO_PASSWORD in .env
# Generate SECRET_KEY: python -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose up
```

Open <http://localhost:3000>.

> The Compose file is a **development convenience** (it mounts source and builds at startup). Don't use it as a production image. ERP, accounting, CRM, HR, vendor orders and document storage are FlowForge's own systems backed by PostgreSQL, not connections to SAP, Salesforce or Workday.

### Demo accounts

Created only when `FF_SEED=1` and a `DEMO_PASSWORD` is set. The password is whatever you put in `.env`.

| Role | Email |
|---|---|
| Admin | `admin@flowforge.demo` |
| Manager | `manager@flowforge.demo` |
| Approver | `approver@flowforge.demo` |
| Requester | `requester@flowforge.demo` |
| Auditor | `auditor@flowforge.demo` |

### Environment variables

| Variable | Required / default | Description |
|---|---|---|
| `DATABASE_URL` | ✅ | PostgreSQL connection string |
| `SECRET_KEY` | ✅ | Session signing key, 32+ characters. If unset in development a key is generated into `backend/.secret_key`; inside a container that file is lost when the container is replaced, which signs everyone out, so set it explicitly |
| `APP_ENV` | – | `development` (default) or `production` |
| `COOKIE_SECURE` | – | Set `1` behind HTTPS (required in production) |
| `SESSION_HOURS` | `12` | Lifetime of a signed-in session |
| `TRUSTED_PROXY_HOPS` | – | Number of trusted load balancers appending to `X-Forwarded-For` (Render: `1`). Default `0` ignores the header; used only for the per-IP login throttle |
| `RATE_LIMIT_PER_MIN` / `RATE_LIMIT_WRITES_PER_MIN` | `600` / `120` | Per-user request budget per minute for signed-in API traffic (reads / writes). Over budget returns `429` with `Retry-After`. `0` disables. Counted per process, so with N workers the effective limit is up to N times higher |
| `FLOWFORGE_API_URL` | – | Set on the Next.js service when FastAPI is deployed separately; it stops Next.js from starting its own Python process |
| `FLOWFORGE_API_PORT` / `PYTHON_BIN` | `8000` / `python3` | Port of the colocated API, and the interpreter used to start it |
| `FF_SEED` | – | `1` seeds demo data. Keep `0` in production |
| `DEMO_PASSWORD` | – | Password for seeded demo accounts |
| `FF_DEMO_MODE` | `1` dev / `0` production | Enables scripted demo scenarios (`demo:run`) |
| `DEMO_PUBLIC_LOGIN` | off | `1` adds a **Try the demo** button that signs anyone with the URL in as a manager (account `DEMO_PUBLIC_EMAIL`, default `demo@flowforge.demo`, no password). For judging only: turn it off afterwards |
| `DEMO_ROLE_SWITCH` | off | `1` enables one-click login and role switching for the five seeded demo roles. **Anyone with the URL can act as any role while enabled. Demos only; never enable on a public or production deployment.** Blank values are off; the backend always disables this feature when `APP_ENV=production` |
| `DEMO_SESSION_HOURS` | `1` | Lifetime of a demo session |
| `RESEND_API_KEY` / `RESEND_FROM` | – | Send real email over HTTPS through [Resend](https://resend.com). Use this on hosts that block SMTP ports (Render's free tier does). `RESEND_FROM` must be on a domain verified in Resend, written as `name@domain` or `Name <name@domain>` (stray quote marks are stripped; a malformed value fails the send with a clear message and turns the Email card to degraded). Preferred over SMTP when set |
| `RESEND_TIMEOUT` | `15` | Resend request timeout in seconds |
| `SMTP_HOST` / `SMTP_PORT` | – / `587` | Set `SMTP_HOST` to send real email over SMTP instead. Leave both this and `RESEND_API_KEY` empty to stay simulated |
| `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | – | SMTP login and the From address |
| `SMTP_STARTTLS` / `SMTP_TIMEOUT` | `1` / `10` | Use STARTTLS; connection timeout in seconds |
| `SMTP_REDIRECT_TO` | – | Sandbox: deliver every message to this one inbox, with the real recipient in the subject. Without it, mail to reserved demo domains (`*.example`) is skipped, not faked |
| `APP_URL` | `RENDER_EXTERNAL_URL` | Public base URL used in password-reset links. Reset by email is offered only when this **and** an email provider (`RESEND_API_KEY` or `SMTP_HOST`) are set |
| `PASSWORD_RESET_MINUTES` | `30` | How long a reset link stays valid (single use) |
| `FORGOT_IP_LIMIT` / `FORGOT_GLOBAL_LIMIT` | `10` / `200` | Password-reset requests per hour, per client address and overall |
| `OLOSTEP_API_KEY` | – | Turns the Market Intelligence integration live (Olostep web research). Empty keeps it simulated |
| `OLOSTEP_BASE_URL` / `OLOSTEP_TIMEOUT` | `https://api.olostep.com` / `45` | API endpoint and per-request timeout in seconds (research tasks take 3–30 s) |
| `MARKET_TOLERANCE_PCT` | `25` | A vendor unit price more than this far above or below the researched market price is flagged |
| `CRUSTDATA_API_KEY` | – | Turns the Crustdata tools live (company search, contact enrichment, hiring ranking). Empty keeps them simulated: no data, no spend |
| `CRUSTDATA_MAX_CREDITS_PER_CALL` / `CRUSTDATA_DAILY_CREDITS` | `10` / `100` | Per-call credit ceiling and the organisation's rolling 24-hour budget |
| `CRUSTDATA_BASE_URL` / `CRUSTDATA_TIMEOUT` | `https://api.crustdata.com` / `60` | API endpoint and per-request timeout in seconds |
| `LLM_API_KEY` | – | Omit to use the heuristic extractor (`OPENAI_API_KEY` also works) |
| `LLM_BASE_URL` / `LLM_MODEL` | – | OpenAI-compatible endpoint and model |
| `LLM_TIMEOUT` | – | LLM request timeout in seconds, default `12` |
| `API_METRIC_RETENTION_DAYS` | – | Metric retention, default `90` |
| `ROI_CURRENCY` / `ROI_MANUAL_MINUTES` / `ROI_HOURLY_COST` / `ROI_HUMAN_REVIEW_MINUTES` / `ROI_LLM_CALL_COST` / `ROI_TOOL_CALL_COST` | – | Assumptions behind the estimated cost and savings figures (defaults: INR, 45 min, 600/h, 8 min, 1.5, 0.2). They are estimates, not accounting |

### Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Start the Next.js dev server |
| `npm run build` / `npm start` | Production build / serve |
| `npm run lint` | ESLint |
| `npm test` | Frontend tests: pure helpers, UI components and page-level tests with a stubbed API |
| `cd backend && PYTHONPATH=. python -m pytest tests -q` | Backend tests (install `backend/requirements-dev.txt` first) |

---

## 🚢 Production

1. Set `APP_ENV=production`, `COOKIE_SECURE=1`, a unique `SECRET_KEY` (32+ chars) and a managed PostgreSQL `DATABASE_URL`.
2. Build the immutable image from the included `Dockerfile` (runs as a non-root user).
3. Install the backend requirements and apply migrations (the image already contains them in `backend/.pylibs`):
   `cd backend && python -m pip install --target .pylibs -r requirements.txt && PYTHONPATH=.pylibs python -m alembic upgrade head`
4. Create the first tenant administrator:

```bash
FLOWFORGE_ADMIN_EMAIL=admin@example.com \
FLOWFORGE_ADMIN_PASSWORD='a-unique-password-of-at-least-14-characters' \
FLOWFORGE_ADMIN_NAME='Platform Administrator' \
FLOWFORGE_ORG_NAME='Your Organization' \
PYTHONPATH=backend/.pylibs python backend/create_admin.py
```

5. Keep `FF_SEED=0`, never expose PostgreSQL publicly, and use managed backups.

The Alembic baseline is safe on databases that already contain the SQLAlchemy-created schema; add all future changes as new revisions. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## 📁 Project structure

```
FlowForge/
├── backend/
│   ├── alembic/             # migrations
│   ├── app/                 # agents, api, core, decisions, exceptions,
│   │                        # integrations, models, schemas, services, workflows
│   ├── tests/
│   └── create_admin.py      # first-admin bootstrap
├── database/                # schema notes
├── docs/                    # API, ARCHITECTURE, DEPLOYMENT, SYSTEMS, OLOSTEP, CRUSTDATA
├── src/
│   ├── app/                 # routes, login, api
│   ├── components/          # workflow graph, approvals, audit timeline, UI kit
│   └── lib/
├── Dockerfile               # immutable production image
├── docker-compose.yml       # local dev stack
└── .github/workflows/       # CI: frontend, backend, container build
```

---

## 📚 Docs

- [API](docs/API.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Systems of record and email](docs/SYSTEMS.md)
- [Olostep integration (market intelligence)](docs/OLOSTEP.md)
- [Crustdata integration (company, people and hiring data)](docs/CRUSTDATA.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Database](database/README.md)

---

## 🤝 Contributing

Contributions are welcome. Run `npm run lint`, `npm test` and the backend tests before opening a pull request — CI runs those, the backend suite again on PostgreSQL, and a production image build with a smoke test.

## 📄 License

Released under the [MIT License](LICENSE).
