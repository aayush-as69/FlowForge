# Systems of record and email

ERP, accounting, CRM, HR and document storage are **FlowForge-native systems of record**. They are real,
persistent data in PostgreSQL that the matching adapters read and write, and the Integrations page shows them as *live*
with an honest provider name ("FlowForge ERP (system of record)"), not as SAP, Salesforce, NetSuite, Workday or SharePoint.
Implementation: `backend/app/integrations/native.py`, the adapters in `backend/app/integrations/adapters.py`, models at the
end of `backend/app/models/entities.py` and migrations `0007_native_systems` and `0008_vendor_responses`.

## What each system stores

| Integration | Table(s) | What the adapter does |
|---|---|---|
| **ERP** (`erp`) | `erp_documents` | `create_purchase_order` posts one document per organisation and PO number, with `ERP-<po_number>` as the reference and a GL account chosen from the request category (`5010-IT-HARDWARE`, `5020-NETWORK-EQUIPMENT`, `5030-SOFTWARE-LICENSES`, `5040-OFFICE-FURNITURE`, else `5900-GENERAL-PURCHASES`) |
| **Accounting** (`accounting`) | `cost_centers`, `ledger_entries` | `reserve_commitment` locks the cost centre, checks its remaining budget and books the commitment in one transaction, so concurrent orders cannot overspend it together. `release_commitment` returns the budget of a cancelled order. `match_invoice` compares the ERP purchase order, the goods receipt and the vendor's invoice, and stores the result |
| **CRM** (`crm`) | `stakeholders`, `cost_centers` | `get_stakeholder` finds the requester by email, then name. An unknown requester is created from the user directory (department, cost centre, manager) and remembered |
| **HR** (`hr`) | `employees` | `verify_new_hire` checks the purpose looks like a new-hire request and returns the next pending joiner. Once a joiner's start date has passed, a new one is added |
| **Vendor database** (`vendor_db`) | `vendors` | Search and availability read vendor master data |
| **Document storage** (`documents`) | `stored_documents` | `store` saves the content under `doc://flowforge/procurement/<name>#<sha8>`, and `read` returns it. Identical content is stored once |

## What vendors and receivers record

| Table | Recorded by | Contents |
|---|---|---|
| `vendor_confirmations` | the vendor, or staff on their behalf | a delivery date (with optional reference and tracking), or a refusal and its reason |
| `goods_receipts` | the requester, a manager or an administrator | units received so far, date, condition |
| `vendor_invoices` | the vendor, or staff on their behalf | invoice number, quantity, unit price, total |

Implementation: `services/fulfilment.py` and `api/fulfilment.py`. Every row names who recorded it and how (`source`); the workflow
waits in `waiting_external` until it exists.

- **The vendor link** is `/vendor/<token>`. The token is an HMAC over the order and its vendor, so it cannot be guessed, opens one
  order only, and stops working when the vendor is replaced. Whoever holds it acts as the vendor, so only managers and
  administrators can see it. It is emailed with the PO when `APP_URL` and an email provider are set; otherwise copy it from the workflow page.
  Changing `SECRET_KEY` invalidates every link.
- **Prices are all-inclusive.** The match compares the invoice total with the PO total, so tax or freight added on top is a difference
  that a manager accepts or sends back.
- **Refusal.** An approved alternative vendor is tried first and needs its own approval; without one, a manager decides.
- **Correction.** A corrected invoice or receipt withdraws the open review and reruns the match. An accepted difference covers that
  exact invoice and receipt only. One invoice number can be used once per vendor.

## Guarantees

- **Idempotent by identity.** Every write is keyed by its natural identity (organisation, document type, PO number, content hash).
  A retried step or a re-run after an exception returns the same record and never double-posts or double-commits.
- **Tenant-scoped.** Every row carries `org_id`, and every query filters on it. One organisation cannot read another's documents or budgets.
- **Real health.** The health check is a round trip to the database, so *Run health check* shows a measured latency.
- **Cost centres are created on first use** with the default annual budget (₹48,00,000), so a new department works immediately.
  Edit `cost_centers.annual_budget` to set a real budget.

## Existing deployments

Run `alembic upgrade head` (migrations `0007` and `0008`). Confirmations written before `0008` are marked `generated`, because FlowForge
produced them itself; orders still open at that point wait for a real delivery and invoice. On the next start, `ensure_integrations` switches these six integrations to
*live* and replaces the old "(simulated)" provider names. No data is lost.

## What is still simulated, and what is not built

- **Invoice documents.** Invoices are typed into a form. There is no PDF reading, mailbox import or accounting feed.
- **Payment.** FlowForge stops at a matched invoice. It does not pay anyone.
- **New-hire checks.** The HR directory is FlowForge's own and adds a pending joiner when it has none, so the check shows the flow and
  proves nothing about a real person until a real HR system is connected.
- **Seeded history** (`FF_SEED=1`) plays the vendor and the receiver itself. Those rows have the source `seed` and are recorded by *Demo data*.
- **Demo faults.** `erp_timeout` and `vendor_unavailable` still make a system fail once per workflow so the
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
