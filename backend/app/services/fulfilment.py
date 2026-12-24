"""What vendors and receivers tell FlowForge after a purchase order goes out: confirmation or refusal, delivery, invoice.

Nothing in here is generated. Every row comes from the vendor through their private link, or from a member of staff who
is named on it. The procurement workflow pauses until the row it needs exists (see engine._wait_external)."""
from __future__ import annotations

import hashlib
import hmac
from datetime import date, timedelta

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import utcnow
from app.models import (Approval, GoodsReceipt, PurchaseOrder, VendorConfirmation, VendorInvoice, Workflow, WorkflowException,
                        WorkflowStep)
from app.services import audit as audit_service

# Dates are typed in the sender's own time zone, which can be a calendar day away from UTC in either direction.
ZONE_SLACK = timedelta(days=1)
CLOSED = ("completed", "cancelled", "failed")


class FulfilmentError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


# ---- the vendor's private link -----------------------------------------------------------------------------------------

def _mac(po: PurchaseOrder) -> str:
    # The vendor is part of the signature, so a replaced vendor's link stops working.
    message = f"vendor-portal|{po.id}|{po.po_number}|{po.vendor_id}"
    return hmac.new(settings.secret_key.encode(), message.encode(), hashlib.sha256).hexdigest()[:40]


def vendor_path(po: PurchaseOrder) -> str:
    return f"/vendor/{po.id}-{_mac(po)}"


def vendor_link(po: PurchaseOrder) -> str | None:
    """Absolute link for emails; None when this deployment does not know its own address."""
    return f"{settings.app_url}{vendor_path(po)}" if settings.app_url else None


def po_from_token(db: Session, token: str) -> PurchaseOrder | None:
    po_id, _, mac = token.partition("-")
    if not (po_id.isascii() and po_id.isdigit()) or len(po_id) > 9:
        return None
    po = db.get(PurchaseOrder, int(po_id))
    if po is None or not hmac.compare_digest(mac.encode(), _mac(po).encode()):
        return None
    return po


# ---- reading ----------------------------------------------------------------------------------------------------------

def po_for(db: Session, wf: Workflow) -> PurchaseOrder | None:
    return db.query(PurchaseOrder).filter(PurchaseOrder.workflow_id == wf.id).first()


def _one(db: Session, model, org_id: int, po: PurchaseOrder):
    return db.query(model).filter(model.org_id == org_id, model.po_number == po.po_number).populate_existing().first()


def confirmation(db: Session, wf: Workflow, po: PurchaseOrder) -> VendorConfirmation | None:
    """The current vendor's answer. A refusal that a reviewer has asked the vendor to reconsider no longer counts as one."""
    row = _one(db, VendorConfirmation, wf.org_id, po)
    if row is None or row.vendor_id != po.vendor_id:
        return None
    reopened = ((wf.context or {}).get("overrides") or {}).get("reopened_decline")
    return None if row.status == "declined" and reopened == row.created_at.isoformat() else row


def receipt(db: Session, org_id: int, po: PurchaseOrder) -> GoodsReceipt | None:
    return _one(db, GoodsReceipt, org_id, po)


def invoice(db: Session, org_id: int, po: PurchaseOrder) -> VendorInvoice | None:
    return _one(db, VendorInvoice, org_id, po)


def _step(db: Session, wf: Workflow, key: str) -> WorkflowStep | None:
    return db.query(WorkflowStep).filter(WorkflowStep.workflow_id == wf.id, WorkflowStep.key == key).first()


def state(db: Session, wf: Workflow) -> dict | None:
    """Where the order stands after it was issued, and which inputs can be recorded right now."""
    po = po_for(db, wf)
    if po is None or po.status == "draft":
        return None
    conf, rec, inv = confirmation(db, wf, po), receipt(db, wf.org_id, po), invoice(db, wf.org_id, po)
    verified = _step(db, wf, "verification")
    open_ = wf.status not in CLOSED and verified is not None and verified.status not in ("completed", "resolved")
    confirmed = conf is not None and conf.status == "confirmed"
    return {
        "po_number": po.po_number, "po_status": po.status, "ordered_quantity": po.quantity, "unit_price": po.unit_price, "total": po.total,
        "confirmation": {"status": conf.status, "reference": conf.confirmation, "tracking": conf.tracking, "eta_date": conf.eta_date,
                         "note": conf.note, "source": conf.source, "recorded_by": conf.recorded_by, "at": conf.created_at} if conf else None,
        "receipt": {"quantity": rec.quantity, "condition_ok": rec.condition_ok, "received_on": rec.received_on, "note": rec.note,
                    "source": rec.source, "recorded_by": rec.recorded_by, "at": rec.created_at} if rec else None,
        "invoice": {"invoice_number": inv.invoice_number, "quantity": inv.quantity, "unit_price": inv.unit_price, "total": inv.total,
                    "source": inv.source, "recorded_by": inv.recorded_by, "at": inv.created_at} if inv else None,
        "can_confirm": open_ and conf is None, "can_receive": open_ and confirmed, "can_invoice": open_ and confirmed,
    }


# ---- recording --------------------------------------------------------------------------------------------------------

def _require(db: Session, wf: Workflow, what: str) -> tuple[PurchaseOrder, dict]:
    po = po_for(db, wf)
    st = state(db, wf)
    if po is None or st is None:
        raise FulfilmentError("No purchase order has been issued yet.")
    if not st[f"can_{what}"]:
        if wf.status in CLOSED:
            raise FulfilmentError(f"This order is {wf.status}; nothing more can be recorded on it.")
        if what == "confirm":
            raise FulfilmentError("This order has already been answered.")
        if st["confirmation"] is None:
            raise FulfilmentError("The vendor has not confirmed this order yet.")
        raise FulfilmentError("This order has already been checked and closed.")
    return po, st


def _save(db: Session, wf: Workflow, actor: str, action: str, output: dict, step: str, conflict: str) -> bool:
    """Commit the input, then wake the step that waits for it. Returns True when the workflow should be resumed."""
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise FulfilmentError(conflict) from exc
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="user", actor=actor, action=action,
                         output=audit_service.json_safe(output), status="recorded")
    db.commit()  # saved before waking anything: see engine._wait_external
    woken = db.execute(update(WorkflowStep).where(WorkflowStep.workflow_id == wf.id, WorkflowStep.key == step,
                                                  WorkflowStep.status == "waiting_external")
                       .values(status="pending").execution_options(synchronize_session=False)).rowcount
    if woken:
        db.execute(update(Workflow).where(Workflow.id == wf.id, Workflow.status == "waiting_external")
                   .values(status="running").execution_options(synchronize_session=False))
    db.commit()
    db.expire_all()
    return bool(woken)


def record_confirmation(db: Session, wf: Workflow, *, actor: str, source: str, eta_date: date, reference: str | None = None,
                        tracking: str | None = None) -> bool:
    if eta_date < utcnow().date() - ZONE_SLACK:
        raise FulfilmentError("The delivery date cannot be in the past.", 422)
    return _answer(db, wf, actor, source, "order.confirmed", status="confirmed", eta_date=eta_date, confirmation=reference, tracking=tracking)


def record_decline(db: Session, wf: Workflow, *, actor: str, source: str, reason: str) -> bool:
    return _answer(db, wf, actor, source, "order.declined", status="declined", note=reason)


def _answer(db: Session, wf: Workflow, actor: str, source: str, action: str, **values) -> bool:
    po, _ = _require(db, wf, "confirm")
    old = _one(db, VendorConfirmation, wf.org_id, po)
    if old is not None:  # an earlier refusal (since reopened, or by a replaced vendor); it stays in the audit trail
        db.delete(old)
        db.flush()
    db.add(VendorConfirmation(org_id=wf.org_id, po_number=po.po_number, vendor_id=po.vendor_id, source=source, recorded_by=actor, **values))
    return _save(db, wf, actor, action, {"po_number": po.po_number, "source": source, **values}, "fulfillment",
                 "This order has already been answered.")


def record_receipt(db: Session, wf: Workflow, *, actor: str, quantity: int, condition_ok: bool = True, received_on: date | None = None,
                   note: str | None = None, source: str = "staff") -> bool:
    """Record the total received so far. Recording again (a second delivery, a miscount) replaces the figure."""
    po, _ = _require(db, wf, "receive")
    today = utcnow().date()
    received_on = received_on or today
    if received_on > today + ZONE_SLACK:
        raise FulfilmentError("Goods cannot be received on a future date.", 422)
    if not condition_ok and not (note and note.strip()):
        raise FulfilmentError("Describe what is wrong with the goods.", 422)
    row = receipt(db, wf.org_id, po)
    if row is None:
        row = GoodsReceipt(org_id=wf.org_id, po_number=po.po_number)
        db.add(row)
    values = {"quantity": quantity, "condition_ok": condition_ok, "received_on": received_on, "note": note, "source": source}
    for key, value in values.items():
        setattr(row, key, value)
    row.recorded_by, row.created_at = actor, utcnow()
    woken = _save(db, wf, actor, "goods.received", {"po_number": po.po_number, "ordered": po.quantity, **values}, "verification",
                  "Someone else has just recorded this delivery.")
    return _reopen_mismatch(db, wf, actor, "the delivery record was corrected") or woken


def record_invoice(db: Session, wf: Workflow, *, actor: str, source: str, invoice_number: str, quantity: int, unit_price: int,
                   total: int) -> bool:
    po, _ = _require(db, wf, "invoice")
    row = invoice(db, wf.org_id, po)
    if row is None:
        row = VendorInvoice(org_id=wf.org_id, po_number=po.po_number, vendor_id=po.vendor_id)
        db.add(row)
    values = {"invoice_number": invoice_number.strip(), "quantity": quantity, "unit_price": unit_price, "total": total, "source": source}
    for key, value in values.items():
        setattr(row, key, value)
    row.recorded_by, row.created_at = actor, utcnow()
    woken = _save(db, wf, actor, "invoice.received", {"po_number": po.po_number, **values}, "verification",
                  f"Invoice number {values['invoice_number']} has already been used by this vendor for another order.")
    return _reopen_mismatch(db, wf, actor, "a corrected invoice arrived") or woken


def _reopen_mismatch(db: Session, wf: Workflow, actor: str, why: str) -> bool:
    """A correction makes a pending mismatch review pointless: withdraw it and let the match run again."""
    exc = (db.query(WorkflowException).filter(WorkflowException.workflow_id == wf.id, WorkflowException.code == "VERIFICATION_MISMATCH",
                                              WorkflowException.status.in_(["awaiting_review", "escalated"]))
           .order_by(WorkflowException.id.desc()).first())
    if exc is None:
        return False
    withdrawn = db.execute(update(Approval).where(Approval.exception_id == exc.id, Approval.status == "pending")
                           .values(status="superseded", decided_at=utcnow(), decision_note=f"Withdrawn: {why}")
                           .execution_options(synchronize_session=False)).rowcount
    if not withdrawn:  # a reviewer decided at the same moment; their decision stands
        db.rollback()
        return False
    exc.status = "resolving"
    exc.resolution = f"Checked again because {why}"
    step = db.get(WorkflowStep, exc.step_id)
    step.status = "pending"
    step.error = None
    wf.status = "running"
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine", action="approval.superseded",
                         input={"recorded_by": actor}, reason=exc.resolution, status="superseded")
    db.commit()
    return True
