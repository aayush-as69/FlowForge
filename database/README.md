# Database

FlowForge's tables live in the Postgres schema **`flowforge`** and are defined in `backend/app/models/entities.py`. Development and tests build them with `Base.metadata.create_all`; production applies the Alembic migrations in `backend/alembic/versions` (`alembic upgrade head`) and never calls `create_all`. Keeping them in their own schema keeps the application-owned tables isolated from other Postgres objects.

| Table | Entity |
|---|---|
| organizations, users | Organization, User (roles: requester, auditor, approver, manager, admin) |
| business_functions | BusinessFunction (Procurement, Company Sourcing, Expense Approval, IT Access and Invoice Processing are active; the rest are "coming soon") |
| policies | Policy – business rules *and* decision-engine thresholds as data |
| vendors | Vendor – catalog price, historical average, rating, warranty, reliability |
| requests | Request – original text + AI-extracted fields + human corrections |
| workflows, workflow_steps | Workflow, WorkflowStep – persisted state machine (resumable) |
| decisions | Decision – autonomy level, rule trace, actor |
| exceptions | Exception – class, recoverability, resolution trace |
| approvals | Approval – human-in-the-loop requests and outcomes |
| integrations | Integration – connection state, latency, call/failure counters |
| audit_events | AuditEvent – timestamp, actor, action, input, output, result, reason, status |
| purchase_orders | PurchaseOrder |
| cost_centers, ledger_entries | Budgets and commitments (accounting) |
| erp_documents | Posted purchase orders (ERP) |
| stakeholders, employees | CRM and HR records |
| vendor_confirmations | Order confirmations, tracking and ETA |
| stored_documents | Document storage |

The last five rows are the native systems of record; see [docs/SYSTEMS.md](../docs/SYSTEMS.md).

Inspect: `psql $DATABASE_URL -c '\dt flowforge.*'`. Demo users and history are created only when `FF_SEED=1` (off by default).
Also present, not listed above: password_reset_tokens, login_throttles, revoked_tokens, workflow_definitions (data-defined functions and the Workflow Builder), tool_executions (idempotency ledger), api_metrics. One workflow per request is enforced by a unique index on `workflows.request_id`.
