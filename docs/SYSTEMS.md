# Systems of record and email

ERP, accounting, CRM, HR, vendor orders and document storage are **FlowForge-native systems of record**. They are real,
persistent data in PostgreSQL that the matching adapters read and write, and the Integrations page shows them as *live*
with an honest provider name ("FlowForge ERP (system of record)"), not as SAP, Salesforce, NetSuite, Workday or SharePoint.
Implementation: `backend/app/integrations/native.py`, the adapters in `backend/app/integrations/adapters.py`, models at the
end of `backend/app/models/entities.py` and migration `0007_native_systems`.

## What each system stores

| Integration | Table(s) | What the adapter does |
|---|---|---|
| **ERP** (`erp`) | `erp_documents` | `create_purchase_order` posts one document per organisation and PO number, with `ERP-<po_number>` as the reference and a GL account chosen from the request category (`5010-IT-HARDWARE`, `5020-NETWORK-EQUIPMENT`, `5030-SOFTWARE-LICENSES`, `5040-OFFICE-FURNITURE`, else `5900-GENERAL-PURCHASES`) |
| **Accounting** (`accounting`) | `cost_centers`, `ledger_entries` | `check_budget` returns the cost centre's annual budget minus its commitments. `reserve_commitment` books a commitment against that cost centre, so the next budget check sees less. `match_invoice` compares an invoice with the ERP PO total and stores the result |
| **CRM** (`crm`) | `stakeholders`, `cost_centers` | `get_stakeholder` finds the requester by email, then name. An unknown requester is created from the user directory (department, cost centre, manager) and remembered |
| **HR** (`hr`) | `employees` | `verify_new_hire` checks the purpose looks like a new-hire request and returns the next pending joiner. Once a joiner's start date has passed, a new one is added |
| **Vendor database** (`vendor_db`) | `vendors` (already real), `vendor_confirmations` | Search and availability read vendor master data. `confirm_order` stores the vendor's confirmation, tracking number and ETA once per PO |
| **Document storage** (`documents`) | `stored_documents` | `store` saves the content under `doc://flowforge/procurement/<name>#<sha8>`, and `read` returns it. Identical content is stored once |

## Guarantees

- **Idempotent by identity.** Every write is keyed by its natural identity (organisation, document type, PO number, content hash).
  A retried step or a re-run after an exception returns the same record and never double-posts or double-commits.
- **Tenant-scoped.** Every row carries `org_id`, and every query filters on it. One organisation cannot read another's documents or budgets.
- **Real health.** The health check is a round trip to the database, so *Run health check* shows a measured latency.
- **Cost centres are created on first use** with the default annual budget (₹48,00,000), so a new department works immediately.
  Edit `cost_centers.annual_budget` to set a real budget.

## Existing deployments

Run `alembic upgrade head` (migration `0007`). On the next start, `ensure_integrations` switches these six integrations to
*live* and replaces the old "(simulated)" provider names. No data is lost.

## What is still simulated, and what is not built

- **Invoices.** There is no invoice feed yet. `match_invoice` compares against the stored PO total, and the *invoice mismatch*
  demo fault adds a 4.3% variance to show the exception engine. The invoice total is not read from a real invoice.
- **Demo faults.** `erp_timeout`, `vendor_unavailable` and `invoice_mismatch` still make a system fail once per workflow so the
  exception engine can be shown. They are labelled as demo faults.
- **No read API for documents or the ledger** yet. The data is in the tables and the audit trail, and `DocumentStorageAdapter.read` exists.
- **Not SAP, Salesforce, NetSuite, Workday or SharePoint.** To use one of those, implement the same adapter methods against its
  API and register the class under the same key in `ADAPTER_CLASSES`. The workflow and tools do not change.

## Email

The Email integration is live when a provider is configured, and it is simulated and labelled otherwise.

| Provider | Settings | Notes |
|---|---|---|
| **Resend** (HTTPS) | `RESEND_API_KEY`, `RESEND_FROM` | Preferred when set. Works on hosts that block SMTP ports, such as Render's free tier. `RESEND_FROM` must be on a domain verified in Resend |
| **SMTP** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` | Used when no Resend key is set |
| both | `SMTP_REDIRECT_TO` | Sandbox: every message goes to this one inbox, with the real recipient in the subject. Without it, mail to reserved demo domains (`*.example`) is skipped, not faked |

Resend details: each send carries an `Idempotency-Key` (the workflow's key, else a hash of the message) so a retry within 24 hours is
deduplicated by Resend. `429`, `5xx` and a concurrent-idempotency conflict become *unavailable* (retried by the exception engine),
a timeout becomes *timeout*, and any other rejection (an unverified domain, say) is reported with Resend's message. The health check calls
`GET /domains`; a send-only key is rejected there with `restricted_api_key`, which still proves the key is valid, so it counts as healthy.

Password-reset email is offered only when an email provider and `APP_URL` are both set.
