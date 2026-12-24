"""Recording what happens after a purchase order goes out, by staff or by the vendor through their private link."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import has_permission, rate_limit_check, require
from app.models import Organization, PurchaseOrder, Workflow
from app.schemas.api import InvoiceIn, ReceiptIn, VendorConfirmIn, VendorDeclineIn
from app.services import fulfilment as svc
from app.services import runner

router = APIRouter(prefix="/workflows/{wid}", tags=["fulfilment"])
portal_router = APIRouter(prefix="/vendor-portal/{token}", tags=["vendor portal"])

PORTAL_CALLS_PER_MIN = 60


def _is_requester(wf: Workflow, user) -> bool:
    return wf.request is not None and wf.request.requester_id == user.id


def view(db: Session, wf: Workflow, user) -> dict | None:
    """The order's state plus what this user may do. Only operators see the vendor's link: whoever holds it acts as the vendor."""
    st = svc.state(db, wf)
    if st is None:
        return None
    operator = has_permission(user.role, "workflows:operate")
    st["can_confirm"] = st["can_confirm"] and operator
    st["can_invoice"] = st["can_invoice"] and operator
    st["can_receive"] = st["can_receive"] and (operator or _is_requester(wf, user))
    st["vendor_path"] = svc.vendor_path(svc.po_for(db, wf)) if operator else None
    return st


def _workflow(db: Session, user, wid: int, *, requester_ok: bool = False) -> Workflow:
    wf = db.get(Workflow, wid)
    visible = wf is not None and wf.org_id == user.org_id and (user.role != "requester" or _is_requester(wf, user))
    if not visible:
        raise HTTPException(404, "Workflow not found.")
    if not (has_permission(user.role, "workflows:operate") or (requester_ok and _is_requester(wf, user))):
        raise HTTPException(403, "Only a manager, an administrator" + (" or the requester" if requester_ok else "") + " can record this.")
    return wf


def _record(bg: BackgroundTasks, wf: Workflow, fn, *args, **kwargs) -> dict:
    wid = wf.id
    try:
        resume = fn(*args, **kwargs)
    except svc.FulfilmentError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if resume:
        bg.add_task(runner.submit, wid)
    return {"ok": True}


@router.post("/vendor-confirmation")
def staff_confirm(wid: int, body: VendorConfirmIn, bg: BackgroundTasks, db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    wf = _workflow(db, user, wid)
    return _record(bg, wf, svc.record_confirmation, db, wf, actor=user.name, source="staff", **body.model_dump())


@router.post("/vendor-decline")
def staff_decline(wid: int, body: VendorDeclineIn, bg: BackgroundTasks, db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    wf = _workflow(db, user, wid)
    return _record(bg, wf, svc.record_decline, db, wf, actor=user.name, source="staff", reason=body.reason)


@router.post("/goods-receipt")
def goods_receipt(wid: int, body: ReceiptIn, bg: BackgroundTasks, db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    wf = _workflow(db, user, wid, requester_ok=True)
    return _record(bg, wf, svc.record_receipt, db, wf, actor=user.name, **body.model_dump())


@router.post("/invoice")
def staff_invoice(wid: int, body: InvoiceIn, bg: BackgroundTasks, db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    wf = _workflow(db, user, wid)
    return _record(bg, wf, svc.record_invoice, db, wf, actor=user.name, source="staff", **body.model_dump())


# ---- vendor portal: no account, the signed link is the credential ------------------------------------------------------

def _portal(token: str, request: Request, db: Session = Depends(get_db)) -> tuple[PurchaseOrder, Workflow]:
    po = svc.po_from_token(db, token)
    if po is None:
        raise HTTPException(404, "This link is not valid. It may have been replaced; please ask for a new one.")
    wait = rate_limit_check(f"vendor-po:{po.id}", request.method, PORTAL_CALLS_PER_MIN)
    if wait:
        raise HTTPException(429, "Too many requests. Please retry shortly.", headers={"Retry-After": str(wait)})
    return po, db.get(Workflow, po.workflow_id)


def _vendor(po: PurchaseOrder) -> str:
    return f"{po.vendor.name} (vendor link)"


@portal_router.get("")
def portal(ctx=Depends(_portal), db: Session = Depends(get_db)):
    po, wf = ctx
    st = svc.state(db, wf)
    if st is None:
        raise HTTPException(404, "This order has not been issued.")
    conf, inv = st["confirmation"], st["invoice"]
    return {
        "buyer": db.get(Organization, wf.org_id).name, "vendor": po.vendor.name, "po_number": po.po_number, "item": po.item,
        "quantity": po.quantity, "unit_price": po.unit_price, "total": po.total, "required_date": wf.request.required_date if wf.request else None,
        "cancelled": wf.status == "cancelled",
        "confirmation": {k: conf[k] for k in ("status", "reference", "tracking", "eta_date", "note")} if conf else None,
        "invoice": {k: inv[k] for k in ("invoice_number", "quantity", "unit_price", "total")} if inv else None,
        "can_confirm": st["can_confirm"], "can_invoice": st["can_invoice"],
    }


@portal_router.post("/confirm")
def portal_confirm(body: VendorConfirmIn, bg: BackgroundTasks, ctx=Depends(_portal), db: Session = Depends(get_db)):
    po, wf = ctx
    return _record(bg, wf, svc.record_confirmation, db, wf, actor=_vendor(po), source="vendor_portal", **body.model_dump())


@portal_router.post("/decline")
def portal_decline(body: VendorDeclineIn, bg: BackgroundTasks, ctx=Depends(_portal), db: Session = Depends(get_db)):
    po, wf = ctx
    return _record(bg, wf, svc.record_decline, db, wf, actor=_vendor(po), source="vendor_portal", reason=body.reason)


@portal_router.post("/invoice")
def portal_invoice(body: InvoiceIn, bg: BackgroundTasks, ctx=Depends(_portal), db: Session = Depends(get_db)):
    po, wf = ctx
    return _record(bg, wf, svc.record_invoice, db, wf, actor=_vendor(po), source="vendor_portal", **body.model_dump())
