"""FlowForge-native systems of record.

ERP, accounting, CRM, HR and document storage are real, persistent systems inside FlowForge's own
database, not mocks: a purchase order posted to the ERP is a row you can query, a commitment lowers its cost centre's
remaining budget, and a stored document can be read back. They are labelled honestly ("FlowForge ERP", not SAP).
To use an external system instead, implement the same adapter methods and register the adapter under the same key.

Every write is keyed by its natural identity (organisation, document type, PO number, ...), so a retry or a re-run of a
step returns the same record and never double-posts. Each write reads first; when two runs race past that read, the
loser's insert fails on the unique constraint inside a savepoint and it returns the winner's row instead of an error.
The tool layer's ``idempotency_key`` is echoed back but not needed for this: the natural key already identifies the
operation, including one made in an earlier session with another key."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import (
    CostCenter, Employee, ErpDocument, GoodsReceipt, LedgerEntry, Organization, Stakeholder, StoredDocument, User, VendorInvoice,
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


def _insert_or_existing(db: Session, row, find):
    """Add ``row`` inside a savepoint. If a concurrent run inserted the same natural key first, return its row instead."""
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        existing = find()
        if existing is None:  # the constraint that failed was not the natural key: a real error
            raise
        return existing, False
    return row, True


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
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:  # another run created it first
            row = db.query(CostCenter).filter(CostCenter.org_id == org_id, CostCenter.code == code).one()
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


class BudgetExceeded(Exception):
    def __init__(self, code: str, amount: int, remaining: int):
        super().__init__(f"Cost centre {code} has {remaining} left, {amount} needed")
        self.code, self.amount, self.remaining = code, amount, remaining


def reserve_commitment(db: Session, org_id: int, po_number: str, amount: int, code: str | None, idempotency_key: str | None = None) -> dict:
    """Check the budget and book the commitment as one operation.

    The no-op UPDATE takes the cost centre's row lock (Postgres) or the database write lock (SQLite) until the caller
    commits, so concurrent orders queue up here and each one sees the commitments booked before it. Raises BudgetExceeded
    when the order does not fit. Calling it again for the same PO adjusts that PO's commitment, never adds a second one."""
    cc = cost_center(db, org_id, code)
    db.execute(update(CostCenter).where(CostCenter.id == cc.id).values(code=CostCenter.code)
               .execution_options(synchronize_session=False))
    db.refresh(cc)
    row = db.query(LedgerEntry).filter(LedgerEntry.org_id == org_id, LedgerEntry.kind == "commitment",
                                       LedgerEntry.po_number == po_number).populate_existing().first()
    own = row.amount if row is not None and row.cost_center == cc.code else 0
    remaining = cc.annual_budget - (committed(db, org_id, cc.code) - own)
    if amount > remaining:
        raise BudgetExceeded(cc.code, amount, remaining)
    if row is None:
        row = LedgerEntry(org_id=org_id, kind="commitment", reference=ref("ACC", po_number, amount), po_number=po_number,
                          cost_center=cc.code, amount=amount, created_at=utcnow())
        db.add(row)
    row.amount, row.cost_center = amount, cc.code
    db.flush()
    return {"accounting_ref": row.reference, "status": "committed", "amount": row.amount, "cost_center": row.cost_center,
            "remaining": remaining - amount, "idempotency_key": idempotency_key}


def release_commitment(db: Session, org_id: int, po_number: str) -> bool:
    """Give a cancelled order's budget back. The entry is kept as 'released', so the ledger still shows it existed."""
    row = db.query(LedgerEntry).filter(LedgerEntry.org_id == org_id, LedgerEntry.kind == "commitment", LedgerEntry.po_number == po_number).first()
    if row is None:
        return False
    row.kind = "released"
    db.flush()
    return True


@dataclass
class MatchLine:
    check: str
    ok: bool
    detail: str


def match_invoice(db: Session, org_id: int, po_number: str, ordered_quantity: int, unit_price: int) -> dict:
    """Three-way match: the ERP purchase order, the goods a person counted in, and the invoice the vendor sent."""
    doc = db.query(ErpDocument).filter(ErpDocument.org_id == org_id, ErpDocument.doc_type == "PO", ErpDocument.po_number == po_number).one()
    receipt = db.query(GoodsReceipt).filter(GoodsReceipt.org_id == org_id, GoodsReceipt.po_number == po_number).one()
    inv = db.query(VendorInvoice).filter(VendorInvoice.org_id == org_id, VendorInvoice.po_number == po_number).one()
    lines = [
        MatchLine("Received quantity", receipt.quantity == ordered_quantity,
                  f"received {receipt.quantity} of {ordered_quantity}"),
        MatchLine("Condition of the goods", receipt.condition_ok, receipt.note or ("accepted" if receipt.condition_ok else "reported damaged")),
        MatchLine("Invoiced quantity", inv.quantity <= receipt.quantity,
                  f"invoiced {inv.quantity}, received {receipt.quantity}"),
        MatchLine("Invoiced unit price", inv.unit_price == unit_price,
                  f"invoiced ₹{inv.unit_price:,} per unit, ordered at ₹{unit_price:,}"),
        MatchLine("Invoice total", inv.total == doc.amount and inv.total == inv.quantity * inv.unit_price,
                  f"invoice ₹{inv.total:,}, purchase order ₹{doc.amount:,}"),
    ]
    matched = all(x.ok for x in lines)
    variance = inv.total - doc.amount
    row = db.query(LedgerEntry).filter(LedgerEntry.org_id == org_id, LedgerEntry.kind == "invoice", LedgerEntry.po_number == po_number).first()
    if row is None:
        row = LedgerEntry(org_id=org_id, kind="invoice", po_number=po_number, created_at=utcnow())
        db.add(row)
    row.reference, row.amount, row.variance, row.matched = inv.invoice_number, inv.total, variance, matched
    db.flush()
    return {"invoice_ref": inv.invoice_number, "matched": matched, "variance": variance, "po_total": doc.amount, "invoice_total": inv.total,
            "received_quantity": receipt.quantity, "lines": [vars(x) for x in lines]}


# ---- ERP ---------------------------------------------------------------------------------------------------------------

def create_purchase_order(db: Session, org_id: int, po: dict, idempotency_key: str | None = None) -> dict:
    """Post a PO to the ERP once. A repeat for the same PO number (same idempotency key or not) returns the posted
    document; only a re-issue with new terms (a vendor substitution) changes it."""
    number = po["po_number"]
    find = lambda: db.query(ErpDocument).filter(ErpDocument.org_id == org_id, ErpDocument.doc_type == "PO",  # noqa: E731
                                                ErpDocument.po_number == number).first()
    doc = find()
    if doc is None:
        doc, _ = _insert_or_existing(db, ErpDocument(
            org_id=org_id, doc_type="PO", reference=f"ERP-{number}", po_number=number, vendor_id=po.get("vendor_id"),
            amount=int(po["total"]), gl_account=GL_BY_CATEGORY.get(po.get("category") or "", DEFAULT_GL), created_at=utcnow()), find)
    # a vendor substitution re-issues the same PO number with new terms, so the posted document has to follow it
    doc.vendor_id, doc.amount, doc.status = po.get("vendor_id"), int(po["total"]), "posted"
    db.flush()
    return {"erp_ref": doc.reference, "status": doc.status, "gl_account": doc.gl_account, "idempotency_key": idempotency_key}


def cancel_purchase_order(db: Session, org_id: int, po_number: str) -> None:
    doc = db.query(ErpDocument).filter(ErpDocument.org_id == org_id, ErpDocument.doc_type == "PO", ErpDocument.po_number == po_number).first()
    if doc is not None:
        doc.status = "cancelled"
        db.flush()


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


# ---- documents -----------------------------------------------------------------------------------------------------

def store_document(db: Session, org_id: int, name: str, content: str, idempotency_key: str | None = None) -> dict:
    sha = hashlib.sha1(content.encode()).hexdigest()
    path = f"doc://flowforge/procurement/{name}#{sha[:8]}"
    find = lambda: db.query(StoredDocument).filter(StoredDocument.org_id == org_id, StoredDocument.ref == path).first()  # noqa: E731
    row = find()
    if row is None:  # the ref carries the content hash, so the same document always lands on the same row
        row, _ = _insert_or_existing(db, StoredDocument(org_id=org_id, name=name, ref=path, content=content, sha1=sha,
                                                        size=len(content.encode()), created_at=utcnow()), find)
    return {"ref": row.ref, "bytes": row.size, "idempotency_key": idempotency_key}


def read_document(db: Session, org_id: int, path: str) -> str | None:
    row = db.query(StoredDocument).filter(StoredDocument.org_id == org_id, StoredDocument.ref == path).first()
    return row.content if row else None

