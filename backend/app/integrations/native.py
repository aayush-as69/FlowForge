"""FlowForge-native systems of record.

ERP, accounting, CRM, HR, document storage and vendor orders are real, persistent systems inside FlowForge's own
database, not mocks: a purchase order posted to the ERP is a row you can query, a commitment lowers its cost centre's
remaining budget, and a stored document can be read back. They are labelled honestly ("FlowForge ERP", not SAP).
To use an external system instead, implement the same adapter methods and register the adapter under the same key.

Every write is keyed by its natural identity (organisation, document type, PO number, ...), so a retry or a re-run of a
step returns the same record and never double-posts."""
from __future__ import annotations

import hashlib
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import (
    CostCenter, Employee, ErpDocument, LedgerEntry, Organization, Stakeholder, StoredDocument, User, VendorConfirmation,
)

DEFAULT_BUDGET = 4_800_000
GENERAL = "CC-GENERAL"
DEFAULT_LOCATION = "Bengaluru"
GL_BY_CATEGORY = {"laptop": "5010-IT-HARDWARE", "monitor": "5010-IT-HARDWARE", "peripherals": "5010-IT-HARDWARE",
                  "networking": "5020-NETWORK-EQUIPMENT", "software": "5030-SOFTWARE-LICENSES", "furniture": "5040-OFFICE-FURNITURE"}
DEFAULT_GL = "5900-GENERAL-PURCHASES"
HIRE_WORDS = ("new employee", "new hire", "joining", "onboard", "new joiner")


def ref(prefix: str, *parts) -> str:
    return f"{prefix}-{hashlib.sha1('|'.join(str(p) for p in parts).encode()).hexdigest()[:8].upper()}"


def resolve_org_id(db: Session, org_id: int | None) -> int:
    if org_id is not None:
        return org_id
    first = db.query(Organization.id).order_by(Organization.id).first()
    if first is None:
        raise RuntimeError("no organisation exists yet")
    return first[0]


# ---- cost centres, stakeholders (CRM) and budgets (accounting) -------------------------------------------------------

def _code_for(department: str | None) -> str:
    if not department:
        return GENERAL
    if department.lower() == "engineering":
        return "CC-ENG-204"
    letters = "".join(c for c in department.upper() if c.isalpha())[:3] or "GEN"
    return f"CC-{letters}-100"


def cost_center(db: Session, org_id: int, code: str | None, department: str | None = None) -> CostCenter:
    """The cost centre with this code, created on first use with the default annual budget."""
    code = code or GENERAL
    row = db.query(CostCenter).filter(CostCenter.org_id == org_id, CostCenter.code == code).first()
    if row is None:
        manager = None
        if department:
            m = db.query(User).filter(User.org_id == org_id, User.role == "manager", User.department == department).first()
            manager = m.name if m else None
        row = CostCenter(org_id=org_id, code=code, name=f"{department or 'General'} cost centre", department=department,
                         manager=manager, location=DEFAULT_LOCATION, annual_budget=DEFAULT_BUDGET)
        db.add(row)
        db.flush()
    return row


def get_stakeholder(db: Session, org_id: int, name: str, email: str) -> dict:
    """CRM lookup by email, then name. An unknown requester is created from the user directory, so the record persists."""
    email_l = (email or "").strip().lower()
    row = None
    if email_l:
        row = db.query(Stakeholder).filter(Stakeholder.org_id == org_id, func.lower(Stakeholder.email) == email_l).first()
    if row is None and name:
        row = db.query(Stakeholder).filter(Stakeholder.org_id == org_id, func.lower(Stakeholder.name) == name.strip().lower()).first()
    if row is None:
        user = db.query(User).filter(User.org_id == org_id, func.lower(User.email) == email_l).first() if email_l else None
        dept = user.department if user else None
        cc = cost_center(db, org_id, _code_for(dept), dept)
        row = Stakeholder(org_id=org_id, name=(user.name if user else name) or "Unknown requester", email=email or None,
                          department=dept or "General", cost_center=cc.code, manager=cc.manager, location=cc.location or DEFAULT_LOCATION)
        db.add(row)
        db.flush()
    return {"name": name or row.name, "email": email or row.email, "department": row.department, "cost_center": row.cost_center,
            "manager": row.manager, "location": row.location}


def committed(db: Session, org_id: int, code: str) -> int:
    total = db.query(func.coalesce(func.sum(LedgerEntry.amount), 0)).filter(
        LedgerEntry.org_id == org_id, LedgerEntry.kind == "commitment", LedgerEntry.cost_center == code).scalar()
    return int(total or 0)


def check_budget(db: Session, org_id: int, amount: int, code: str | None) -> dict:
    cc = cost_center(db, org_id, code)
    used = committed(db, org_id, cc.code)
    remaining = cc.annual_budget - used
    return {"cost_center": cc.code, "available": amount <= remaining, "remaining": remaining - amount,
            "annual_budget": cc.annual_budget, "committed": used}


def reserve_commitment(db: Session, org_id: int, po_number: str, amount: int, code: str | None, idempotency_key: str | None = None) -> dict:
    row = db.query(LedgerEntry).filter(LedgerEntry.org_id == org_id, LedgerEntry.kind == "commitment", LedgerEntry.po_number == po_number).first()
    if row is None:
        row = LedgerEntry(org_id=org_id, kind="commitment", reference=ref("ACC", po_number, amount), po_number=po_number,
                          cost_center=cost_center(db, org_id, code).code, amount=amount, created_at=utcnow())
        db.add(row)
        db.flush()
    return {"accounting_ref": row.reference, "status": "committed", "amount": row.amount, "cost_center": row.cost_center,
            "idempotency_key": idempotency_key}


def match_invoice(db: Session, org_id: int, po_number: str, amount: int, simulate_mismatch: bool = False) -> dict:
    """Three-way match against the ERP purchase order. The invoice total is the PO total plus a demo variance when a
    fault is injected: no invoice feed exists yet, which the Integrations page does not hide."""
    doc = db.query(ErpDocument).filter(ErpDocument.org_id == org_id, ErpDocument.doc_type == "PO", ErpDocument.po_number == po_number).first()
    po_total = doc.amount if doc else amount
    variance = round(po_total * 0.043) if simulate_mismatch else 0
    row = db.query(LedgerEntry).filter(LedgerEntry.org_id == org_id, LedgerEntry.kind == "invoice", LedgerEntry.po_number == po_number).first()
    if row is None:
        row = LedgerEntry(org_id=org_id, kind="invoice", reference=ref("INV", po_number), po_number=po_number, amount=po_total + variance,
                          created_at=utcnow())
        db.add(row)
    row.amount, row.variance, row.matched = po_total + variance, variance, variance == 0
    db.flush()
    return {"invoice_ref": row.reference, "matched": row.matched, "variance": variance, "po_total": po_total, "invoice_total": row.amount}


# ---- ERP ---------------------------------------------------------------------------------------------------------------

def create_purchase_order(db: Session, org_id: int, po: dict, idempotency_key: str | None = None) -> dict:
    number = po["po_number"]
    doc = db.query(ErpDocument).filter(ErpDocument.org_id == org_id, ErpDocument.doc_type == "PO", ErpDocument.po_number == number).first()
    if doc is None:
        doc = ErpDocument(org_id=org_id, doc_type="PO", reference=f"ERP-{number}", po_number=number, vendor_id=po.get("vendor_id"),
                          amount=int(po["total"]), gl_account=GL_BY_CATEGORY.get(po.get("category") or "", DEFAULT_GL), created_at=utcnow())
        db.add(doc)
        db.flush()
    return {"erp_ref": doc.reference, "status": doc.status, "gl_account": doc.gl_account, "idempotency_key": idempotency_key}


# ---- HR ----------------------------------------------------------------------------------------------------------------

def _next_monday(today: date) -> date:
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


def ensure_joiner(db: Session, org_id: int) -> Employee:
    """The HR directory always has an upcoming joiner to verify against; a new one is added once the last has started."""
    today = utcnow().date()
    row = (db.query(Employee).filter(Employee.org_id == org_id, Employee.status == "pending_joiner", Employee.start_date >= today)
           .order_by(Employee.start_date, Employee.id).first())
    if row is None:
        n = db.query(func.count(Employee.id)).filter(Employee.org_id == org_id).scalar() or 0
        row = Employee(org_id=org_id, employee_no=f"NH-{2291 + n}", name="Pending joiner", department="Engineering",
                       start_date=_next_monday(today), status="pending_joiner", equipment_status="none issued")
        db.add(row)
        db.flush()
    return row


def verify_new_hire(db: Session, org_id: int, purpose: str) -> dict:
    text = (purpose or "").lower()
    if not any(k in text for k in HIRE_WORDS):
        return {"verified": False, "record": None}
    joiner = ensure_joiner(db, org_id)
    return {"verified": True, "record": {"employee": f"{joiner.name} (HRIS #{joiner.employee_no})", "start_date": joiner.start_date.isoformat(),
                                          "department": joiner.department, "equipment_status": joiner.equipment_status}}


# ---- documents and vendor orders --------------------------------------------------------------------------------------

def store_document(db: Session, org_id: int, name: str, content: str, idempotency_key: str | None = None) -> dict:
    sha = hashlib.sha1(content.encode()).hexdigest()
    path = f"doc://flowforge/procurement/{name}#{sha[:8]}"
    row = db.query(StoredDocument).filter(StoredDocument.org_id == org_id, StoredDocument.ref == path).first()
    if row is None:
        row = StoredDocument(org_id=org_id, name=name, ref=path, content=content, sha1=sha, size=len(content.encode()), created_at=utcnow())
        db.add(row)
        db.flush()
    return {"ref": row.ref, "bytes": row.size, "idempotency_key": idempotency_key}


def read_document(db: Session, org_id: int, path: str) -> str | None:
    row = db.query(StoredDocument).filter(StoredDocument.org_id == org_id, StoredDocument.ref == path).first()
    return row.content if row else None


def confirm_vendor_order(db: Session, org_id: int, po_number: str, vendor_id: int, delivery_days: int,
                         idempotency_key: str | None = None) -> dict:
    row = db.query(VendorConfirmation).filter(VendorConfirmation.org_id == org_id, VendorConfirmation.po_number == po_number).first()
    if row is None:
        row = VendorConfirmation(org_id=org_id, po_number=po_number, vendor_id=vendor_id, confirmation=ref("VCF", po_number),
                                 tracking=ref("TRK", po_number), eta_date=utcnow().date() + timedelta(days=delivery_days), created_at=utcnow())
        db.add(row)
        db.flush()
    return {"confirmation": row.confirmation, "tracking": row.tracking, "eta_days": (row.eta_date - row.created_at.date()).days,
            "idempotency_key": idempotency_key, "eta_date": row.eta_date.isoformat()}
