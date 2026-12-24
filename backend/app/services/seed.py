"""Demo data. Base seed = organisation, users, functions, policies, vendors, integrations.
History seed = realistic past workflows produced by running the REAL engine (then back-dated)."""
from __future__ import annotations

import logging
import random
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import utcnow
from app.core.security import hash_password
from app.integrations.adapters import NATIVE_KEYS
from app.models import (Approval, BusinessFunction, Decision, Integration, Organization, Policy, PurchaseOrder,
                        User, Vendor, Workflow, WorkflowException, WorkflowStep)
from app.services import approvals as approval_service
from app.services import audit as audit_service
from app.services import fulfilment
from app.services import requests as request_service
from app.workflows import engine as wf_engine

log = logging.getLogger("flowforge.seed")

USERS = [
    ("admin@flowforge.demo", "Aarav Kapoor", "admin", "Operations"),
    ("manager@flowforge.demo", "Meera Iyer", "manager", "Engineering"),
    ("approver@flowforge.demo", "Priya Nair", "approver", "Procurement"),
    ("requester@flowforge.demo", "Ananya Rao", "requester", "Engineering"),
    ("auditor@flowforge.demo", "Vikram Shah", "auditor", "Compliance"),
    ("karthik@flowforge.demo", "Karthik Menon", "requester", "IT Operations"),
    ("sneha@flowforge.demo", "Sneha Joshi", "requester", "Finance"),
]

FUNCTIONS = [
    ("procurement", "Procurement", "From purchase request to purchase order, ERP posting and verified fulfilment.", "active",
     "Request → vendor selection → PO → ERP → verified delivery"),
    ("expense_approval", "Expense Approval", "Everyday expenses recorded automatically within the limit, routed to a manager above it.", "active",
     "Expense → limit check → manager approval → recorded"),
    ("it_access", "IT Access Requests", "Read-only tool access is granted automatically; privileged or production access goes to an admin.", "active",
     "Request → risk check → admin approval → requester emailed"),
    ("invoice_processing", "Invoice Processing", "Invoices under the payment limit are accepted; larger ones go to an approver; missing amounts are blocked.", "active",
     "Invoice → amount check → approver → ready to post"),
    ("sourcing", "Company Sourcing", "Recently funded companies by city and round, with headcount and founders, from Crustdata.", "active",
     "Request → search filters → Crustdata → shortlist"),
    ("finance_ops", "Finance Operations", "Invoice matching, payment runs and month-end reconciliation.", "coming_soon",
     "Invoice → match → approve → pay → reconcile"),
    ("employee_onboarding", "Employee Onboarding", "Accounts, equipment, access and orientation for every new joiner.", "coming_soon",
     "Offer accepted → provisioned → day-one ready"),
    ("collections", "Collections", "Dunning, payment follow-up and dispute resolution.", "coming_soon",
     "Overdue → contact → resolve → cash received"),
    ("compliance", "Compliance", "Continuous control testing, evidence collection and reporting.", "coming_soon",
     "Control → evidence → test → remediate"),
]

CATEGORIES = ["laptop", "monitor", "peripherals", "furniture", "software", "networking"]

POLICIES = [
    ("allowed_categories", "Approved procurement categories", "category", "allowed_categories", {"categories": CATEGORIES}, "block",
     "Only these categories may be procured through FlowForge. Anything else is blocked for administrator review."),
    ("budget_limit", "Per-request budget ceiling", "budget", "budget_limit", {"max_amount": 1_000_000}, "block",
     "Requests above this value must go through formal tendering."),
    ("quantity_limit", "Maximum quantity per request", "budget", "quantity_limit", {"max_quantity": 50}, "block",
     "Guards against fat-finger and bulk-buy errors."),
    ("approval_manager", "Manager approval threshold", "approval", "approval_threshold", {"amount": 50_000, "role": "manager"}, "warn",
     "Spend at or above this amount needs manager approval."),
    ("approval_admin", "Executive approval threshold", "approval", "approval_threshold", {"amount": 250_000, "role": "admin"}, "warn",
     "High-value spend needs an accountable executive decision."),
    ("required_fields", "Request documentation", "documentation", "required_fields", {"fields": ["purpose", "required_date"]}, "warn",
     "Purpose and required date must be documented for audit."),
    ("hr_new_hire", "New-hire equipment verified in HR", "organization", "hr_verification",
     {"categories": ["laptop", "monitor", "peripherals"],
      "purpose_keywords": ["new employee", "new hire", "joining", "onboard", "joiner"]}, "warn",
     "If equipment is requested for a new joiner, the HR system must confirm the hire."),
    ("vendor_approved", "Approved vendors only", "vendor", "vendor_approved_required", {}, "block",
     "Purchase orders may only be placed with vendors on the approved list."),
    ("min_quotes", "Minimum vendor comparison", "vendor", "min_vendor_quotes", {"min": 2}, "warn",
     "At least two eligible vendors should be compared."),
    ("vendor_scoring", "Vendor scoring weights", "vendor", "vendor_scoring",
     {"weights": {"price": 0.25, "delivery": 0.20, "rating": 0.20, "warranty": 0.10, "reliability": 0.20, "compliance": 0.05}}, "warn",
     "Relative importance of each factor when ranking vendors (should sum to 1)."),
    ("auto_limit", "Autonomous execution limit (Level 1)", "decision", "auto_execute_limit", {"max_amount": 50_000}, "warn",
     "At or below this value, with an approved vendor and clean policies, FlowForge executes without a human."),
    ("human_limit", "Human decision threshold (Level 3)", "decision", "human_decision_limit", {"min_amount": 250_000}, "warn",
     "At or above this value a human must make the final, accountable decision."),
    ("price_anomaly", "Price anomaly threshold", "decision", "price_anomaly", {"threshold_pct": 15}, "warn",
     "A quote this far above the vendor's historical average triggers an exception and review."),
    ("min_alt_reliability", "Minimum reliability for auto-substitution", "exception", "min_alt_reliability", {"min": 95}, "warn",
     "FlowForge will only substitute an alternative vendor automatically if its reliability meets this score."),
]

BASE = {"laptop": 80_000, "monitor": 28_000, "peripherals": 3_200, "furniture": 14_000, "software": 9_000, "networking": 85_000}
# name, approved, available, price mult, hist mult, delivery, rating, warranty, reliability, compliance, categories, email
VENDORS = [
    ("Apex Technologies", True, True, 1.00, 0.98, 3, 4.7, 3, 94, 96, CATEGORIES, "sales@apex-tech.example"),
    ("Bluepeak Systems", True, True, 1.06, 0.95, 2, 4.9, 3, 98, 100, CATEGORIES, "orders@bluepeak.example"),
    ("Corvus IT Supplies", True, True, 0.93, 0.94, 7, 4.2, 1, 88, 92, CATEGORIES[:-1], "supply@corvus-it.example"),
    ("Dealzone Traders", False, True, 0.85, 0.87, 2, 4.0, 1, 71, 60, ["laptop", "monitor", "peripherals"], "hello@dealzone.example"),
    ("Everline Computers", True, False, 1.03, 1.00, 4, 4.5, 2, 90, 94, ["laptop", "furniture"], "b2b@everline.example"),
]
LAPTOP = {"Apex Technologies": (82_000, 80_000), "Bluepeak Systems": (91_000, 77_100), "Corvus IT Supplies": (76_000, 75_200),
          "Dealzone Traders": (69_000, 70_000), "Everline Computers": (88_000, 86_500)}

INTEGRATIONS = [
    ("erp", "ERP", "Purchase orders, GL postings and commitments", "FlowForge ERP (system of record)",
     ["Create purchase order", "Post GL commitment", "Read cost centres"]),
    ("vendor_db", "Vendor Database", "Vendor master data, catalogs and availability", "FlowForge Vendor Master (system of record)",
     ["Search vendors", "Confirm availability"]),
    ("hr", "HR System", "Employee records, joiners and equipment entitlement", "FlowForge HR Directory (system of record)", ["Verify new hire"]),
    ("crm", "CRM", "Stakeholder, department and cost-centre context", "FlowForge CRM (system of record)", ["Look up stakeholder"]),
    ("email", "Email", "Notifications to vendors and requesters", "Email (simulated until SMTP or Resend is configured)", ["Send email"]),
    ("accounting", "Accounting", "Budget reservations and three-way invoice matching", "FlowForge Ledger (system of record)",
     ["Reserve budget", "Release commitment", "Three-way match"]),
    ("documents", "Document Storage", "Request archives and purchase order documents", "FlowForge Document Store (system of record)", ["Store document"]),
    ("market_intel", "Market Intelligence", "Live web research: market price benchmarks and vendor reputation signals",
     "Olostep (simulated until OLOSTEP_API_KEY is set)", ["Research market price", "Research vendor signals"]),
    ("people_data", "Company & People Data", "Live company, funding, headcount and founder data for sourcing and due diligence",
     "Crustdata (empty results until CRUSTDATA_API_KEY is set)", ["Find companies by funding round", "Enrich founders"]),
]


DATA_FUNCTIONS = {"expense_approval": "expense-approval", "it_access": "it-access-request", "invoice_processing": "invoice-processing"}  # function key -> builder template that defines it
CODE_FUNCTIONS = {"sourcing"}  # added after the first release, so existing organisations need the row too


def ensure_integrations(db: Session, org: Organization) -> None:
    """Add integrations introduced after an organisation was first seeded. Idempotent."""
    existing = {i.key: i for i in db.query(Integration).filter(Integration.org_id == org.id)}
    changed = False
    for key, name, desc, provider, caps in INTEGRATIONS:
        row = existing.get(key)
        if row is None:
            db.add(Integration(org_id=org.id, key=key, name=name, description=desc, provider=provider,
                               mode="live" if key in NATIVE_KEYS else "mock", status="connected", latency_ms=60,
                               last_checked_at=utcnow(), capabilities=caps))
            changed = True
        elif key in NATIVE_KEYS and (row.mode != "live" or "(simulated)" in (row.provider or "")):
            # earlier versions simulated these systems; they are real system-of-record adapters now
            row.mode, row.provider = "live", provider
            changed = True
    if changed:
        db.commit()


def ensure_data_functions(db: Session, org: Organization) -> None:
    """Functions defined purely as data (a builder spec), plus later code functions. Idempotent, so existing databases
    pick them up on the next start."""
    from app.models import WorkflowDefinitionRecord
    from app.services.builder_templates import BY_KEY

    changed = False
    for i, (key, name, desc, status, outcome) in enumerate(FUNCTIONS):
        if key not in DATA_FUNCTIONS and key not in CODE_FUNCTIONS:
            continue
        if not db.query(BusinessFunction).filter_by(org_id=org.id, key=key).first():
            db.add(BusinessFunction(org_id=org.id, key=key, name=name, description=desc, status=status, outcome=outcome, sort_order=i))
            changed = True
        if key in CODE_FUNCTIONS:
            continue
        tpl = BY_KEY[DATA_FUNCTIONS[key]]
        existing = db.query(WorkflowDefinitionRecord).filter_by(org_id=org.id, key=key).order_by(WorkflowDefinitionRecord.version.desc()).first()
        if existing is not None:
            wanted = {**tpl["spec"], "function_key": key}
            if existing.created_by is None and existing.version == 1 and existing.spec != wanted:
                existing.spec, existing.tests = wanted, tpl["tests"]  # untouched seeded definition: pick up template improvements
                changed = True
        else:
            db.add(WorkflowDefinitionRecord(
                org_id=org.id, key=key, version=1, name=name, description=tpl["description"], status="published",
                spec={**tpl["spec"], "function_key": key}, tests=tpl["tests"], template_key=tpl["key"], published_at=utcnow()))
            changed = True
    if changed:
        db.commit()


def seed_base(db: Session, include_demo_users: bool = True) -> Organization:
    org = db.query(Organization).first()
    if org:
        ensure_data_functions(db, org)
        if include_demo_users and settings.demo_password:
            # An organisation created earlier (for example by create_admin.py) has no demo identities: add any that are missing.
            existing = {email for (email,) in db.query(User.email).filter(User.org_id == org.id)}
            missing = [u for u in USERS if u[0] not in existing]
            if missing:
                pw = hash_password(settings.demo_password)
                for email, name, role, dept in missing:
                    db.add(User(org_id=org.id, email=email, name=name, role=role, department=dept, password_hash=pw))
                db.commit()
        return org
    org = Organization(name="Meridian Industries")
    db.add(org)
    db.flush()
    if include_demo_users:
        if not settings.demo_password:
            raise RuntimeError("DEMO_PASSWORD is required to create demo users.")
        pw = hash_password(settings.demo_password)
        for email, name, role, dept in USERS:
            db.add(User(org_id=org.id, email=email, name=name, role=role, department=dept, password_hash=pw))
    for i, (key, name, desc, status, outcome) in enumerate(FUNCTIONS):
        db.add(BusinessFunction(org_id=org.id, key=key, name=name, description=desc, status=status, outcome=outcome, sort_order=i))
    db.flush()
    for key, name, cat, rule, params, sev, desc in POLICIES:
        db.add(Policy(org_id=org.id, key=key, name=name, category=cat, rule_type=rule, params=params, severity=sev, description=desc))
    for name, approved, avail, pm, hm, days, rating, warranty, rel, comp, cats, email in VENDORS:
        catalog = {c: round(BASE[c] * pm / 100) * 100 for c in cats}
        hist = {c: round(BASE[c] * hm / 100) * 100 for c in cats}
        if "laptop" in cats:
            catalog["laptop"], hist["laptop"] = LAPTOP[name]
        db.add(Vendor(org_id=org.id, name=name, approved=approved, available=avail, categories=cats, catalog=catalog,
                      historical_avg=hist, rating=rating, warranty_years=warranty, delivery_days=days, reliability_score=rel,
                      compliance_score=comp, contact_email=email,
                      notes=None if approved else "Not onboarded: failed compliance review"))
    for key, name, desc, provider, caps in INTEGRATIONS:
        db.add(Integration(org_id=org.id, key=key, name=name, description=desc, provider=provider,
                           mode="live" if key in NATIVE_KEYS else "mock", status="connected", latency_ms=60,
                           last_checked_at=utcnow(), capabilities=caps))
    ensure_data_functions(db, org)
    db.commit()
    return org


# ------------------------------------------------------------------------------------------ history
HISTORY_TEMPLATES = [
    ("Need {n} wireless keyboard and mouse sets for the support team. Budget ₹{b}. Needed by next Friday.", "peripherals", (3, 8), (24_000, 40_000), []),
    ("Please buy {n} docking stations for the design team, budget ₹{b}, required in 5 days.", "peripherals", (2, 6), (22_000, 38_000), []),
    ("Requesting {n} ergonomic chairs for the new floor. Budget ₹{b}. Required by next Monday. Purpose: team expansion", "furniture", (2, 3), (42_000, 48_000), []),
    ("Need {n} 27-inch monitors for the developer team. Budget ₹{b}. Required by next Thursday.", "monitor", (4, 5), (130_000, 160_000), []),
    ("{n} software licences for the analytics team, budget ₹{b}, needed by next Wednesday. Purpose: team expansion", "software", (6, 12), (95_000, 130_000), []),
    ("I need a laptop for a new employee joining next Monday. Budget is ₹1,00,000.", "laptop", (1, 1), (100_000, 100_000), ["erp_timeout"]),
    ("Need {n} monitors for the finance team. Budget ₹{b}. Needed by next Friday.", "monitor", (4, 4), (125_000, 150_000), ["vendor_unavailable"]),
    ("Replacement keyboard and mouse for {n} employees, budget ₹{b}, needed by tomorrow.", "peripherals", (1, 4), (12_000, 22_000), ["erp_timeout"]),
    ("Purchase {n} network switches for the branch office. Budget ₹{b}. Required by next Friday. Purpose: team expansion", "networking", (3, 4), (280_000, 380_000), []),
]
WEIGHTS = [9, 8, 5, 2, 1, 2, 1, 7, 1]


SEED_ACTOR = "Demo data"


def _play_vendor(db: Session, wf: Workflow, overcharge: float = 0) -> None:
    """Answer for the vendor and the receiver in seeded history. The rows say so: source 'seed', recorded by 'Demo data'."""
    st = fulfilment.state(db, wf)
    po = fulfilment.po_for(db, wf)
    if st["can_confirm"]:
        fulfilment.record_confirmation(db, wf, actor=SEED_ACTOR, source="seed", eta_date=utcnow().date() + timedelta(days=po.vendor.delivery_days),
                                       reference=f"SO-{4000 + po.id}")
    elif st["can_receive"]:
        fulfilment.record_receipt(db, wf, actor=SEED_ACTOR, source="seed", quantity=po.quantity)
        unit = round(po.unit_price * (1 + overcharge))
        fulfilment.record_invoice(db, wf, actor=SEED_ACTOR, source="seed", invoice_number=f"INV-{7000 + po.id}", quantity=po.quantity,
                                  unit_price=unit, total=unit * po.quantity)


def _decide_all(db: Session, wf: Workflow, users: dict[str, User], rng: random.Random) -> None:
    for _ in range(9):
        db.refresh(wf)
        if wf.status == "waiting_external":
            _play_vendor(db, wf)
            wf_engine.run(db, wf.id)
            continue
        if wf.status != "waiting_human":
            return
        approval = db.query(Approval).filter(Approval.workflow_id == wf.id, Approval.status == "pending").first()
        user = users["admin"] if approval.assigned_role == "admin" else users["manager"] if approval.assigned_role == "manager" else users["approver"]
        approval_service.decide(db, approval, user, "approve", "Approved after review of vendor comparison and policy results", None)
        wf_engine.run(db, wf.id)


# Typical time a person takes to decide, by role (minutes): seeded history should look like real review queues.
REVIEW_MINUTES = {"approver": (12, 95), "manager": (45, 330), "admin": (120, 900)}


def _spread_decisions(db: Session, wf: Workflow, rng: random.Random, cap: timedelta) -> None:
    """Give decided approvals a believable wait (the engine decides instantly in a seed run).

    The wait is capped so nothing ends up after "now" once the workflow is shifted back in time.
    """
    total = timedelta()
    for a in db.query(Approval).filter(Approval.workflow_id == wf.id, Approval.decided_at.isnot(None)).order_by(Approval.id):
        lo, hi = REVIEW_MINUTES.get(a.assigned_role, (30, 240))
        wait = min(timedelta(minutes=rng.uniform(lo, hi)), cap / 3)
        a.decided_at = a.created_at + wait
        total += wait
    if total and wf.completed_at is not None:
        wf.completed_at = wf.completed_at + total
    db.flush()


def _shift(db: Session, wf: Workflow, delta: timedelta) -> None:
    def move(obj, *cols):
        for c in cols:
            v = getattr(obj, c)
            if v is not None:
                setattr(obj, c, v - delta)

    move(wf, "created_at", "started_at", "completed_at", "updated_at")
    if wf.request:
        move(wf.request, "created_at", "updated_at")
    for s in db.query(WorkflowStep).filter(WorkflowStep.workflow_id == wf.id):
        move(s, "started_at", "completed_at", "updated_at")
    for model, cols in ((Decision, ("created_at",)), (WorkflowException, ("detected_at", "resolved_at")),
                        (Approval, ("created_at", "decided_at")), (PurchaseOrder, ("created_at",))):
        for row in db.query(model).filter(model.workflow_id == wf.id):
            move(row, *cols)
    db.flush()


def seed_history(db: Session, count: int = 34) -> None:
    if db.query(Workflow).count():
        return
    rng = random.Random(11)
    users = {u.email.split("@")[0]: u for u in db.query(User).all()}
    requesters = [users["requester"], users["karthik"], users["sneha"]]
    saved_delay = settings.retry_backoff
    settings.retry_backoff = 0
    try:
        for i in range(count):
            tpl, cat, qty_rng, budget_rng, faults = rng.choices(HISTORY_TEMPLATES, weights=WEIGHTS)[0]
            n = rng.randint(*qty_rng)
            b = rng.randrange(budget_rng[0], budget_rng[1] + 1, 1000)
            text = tpl.format(n=n, b=format(b, ","))
            requester = rng.choice(requesters)
            source = rng.choice(["web_form", "text", "email", "api"])
            hours_ago = rng.uniform(0.3, 9) if i < 10 else rng.uniform(9, 24 * 13)
            # audit rows are immutable, so back-date them as they are written instead of updating them afterwards
            with audit_service.clock_offset(timedelta(hours=hours_ago)):
                req = request_service.create_request(db, requester, text=text, fields=None, source=source, demo_faults=faults)
                if request_service.missing_fields(req):
                    continue
                wf = request_service.start_workflow(db, req, requester, step_delay=0)
                wf_engine.run(db, wf.id)
                _decide_all(db, wf, users, rng)
            # Draw the waits from the main sequence once per workflow, so how many approvals a run needed
            # does not shift the rest of the seeded history.
            _spread_decisions(db, wf, random.Random(rng.random()), timedelta(hours=hours_ago) * 0.9)
            _shift(db, wf, timedelta(hours=hours_ago))
            db.commit()
        _seed_inflight(db, users)
    finally:
        settings.retry_backoff = saved_delay


def _seed_inflight(db: Session, users: dict[str, User]) -> None:
    def launch(requester: str, text: str, faults: list[str] | None = None, minutes: int = 0):
        with audit_service.clock_offset(timedelta(minutes=minutes)):
            req = request_service.create_request(db, users[requester], text=text, fields=None, source="text", demo_faults=faults or [])
            wf = request_service.start_workflow(db, req, users[requester], step_delay=0)
            wf_engine.run(db, wf.id)
        return wf

    launch("karthik", "Need 4 27-inch monitors for the platform team. Budget ₹1,40,000. Required by next Thursday.")
    launch("sneha", "Purchase 4 network switches for the Pune office. Budget ₹3,80,000. Required by next Friday. Purpose: team expansion")
    wf = launch("requester", "Laptop for a new hire joining next Monday. Budget ₹1,00,000. Needs 32GB RAM.", minutes=38)
    # a second laptop request whose review is escalated by the first-line approver
    wf2 = launch("sneha", "I need a laptop for a new employee joining next Monday. Budget is ₹1,00,000.", minutes=22)
    approval = db.query(Approval).filter(Approval.workflow_id == wf2.id, Approval.status == "pending").first()
    if approval:
        with audit_service.clock_offset(timedelta(minutes=22)):
            approval_service.decide(db, approval, users["approver"], "escalate",
                                    "Premium is material and I would like a manager to own this call", None)
    disputed = launch("karthik", "Need 6 docking stations for the design team. Budget ₹30,000. Required by next Friday.", minutes=55)
    with audit_service.clock_offset(timedelta(minutes=54)):  # this vendor invoices more than it quoted
        for _ in range(2):
            db.refresh(disputed)
            _play_vendor(db, disputed, overcharge=0.043)
            wf_engine.run(db, disputed.id)
    for w, mins in ((wf, 38), (wf2, 22), (disputed, 55)):
        _shift(db, w, timedelta(minutes=mins))
    db.commit()


def ensure_public_demo_user(db: Session) -> None:
    """The account behind the one-click demo login: a manager whose password nobody knows (a random hash), so it can only be
    reached through that endpoint, and only while DEMO_PUBLIC_LOGIN=1."""
    import secrets

    from app.core.config import settings
    from app.core.security import hash_password

    org = db.query(Organization).first()
    if org is None or db.query(User).filter(User.email == settings.demo_public_email).first():
        return
    db.add(User(org_id=org.id, email=settings.demo_public_email, name="Demo visitor", role="manager", department="Demo",
                password_hash=hash_password(secrets.token_urlsafe(32))))
    db.commit()
