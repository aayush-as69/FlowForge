"""Shared test helpers: logging in as demo users, creating users, driving requests and approvals."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import utcnow
from app.core.security import hash_password
from app.main import app
from app.models import User, Vendor
from app.services import fulfilment
from app.services import requests as rs
from app.workflows import engine as wf_engine

NETWORK_REQUEST = ("Purchase 4 network switches for the Pune office. Budget ₹3,80,000. Required by next Friday. "
                   "Purpose: team expansion")
LAPTOP_REQUEST = "Purchase a laptop for a new employee joining next Monday. Budget ₹1,00,000."


def client_for(who: str, password: str | None = None, host: str | None = None) -> TestClient:
    kwargs = {"client": (host, 50000)} if host else {}
    c = TestClient(app, raise_server_exceptions=False, **kwargs)
    email = who if "@" in who else f"{who}@flowforge.demo"
    r = c.post("/api/auth/login", json={"email": email, "password": password or settings.demo_password})
    assert r.status_code == 200, r.text
    return c


def add_user(db, *, org_id: int, email: str, role: str, password: str = "pw-for-tests") -> str:
    db.add(User(org_id=org_id, email=email, name=email.split("@")[0].title(), role=role,
                password_hash=hash_password(password), is_active=True))
    db.commit()
    return password


def vendor_ids(db) -> dict[str, int]:
    return {v.name: v.id for v in db.query(Vendor).all()}


def start_primary_demo(admin) -> int:
    """Laptop scenario: Bluepeak is 18% above its historical average -> price-anomaly review for an approver."""
    r = admin.post("/api/functions/procurement/demo", json={"scenario": "laptop_primary"})
    assert r.status_code == 202, r.text
    return r.json()["workflow_id"]


def pending_approval(client) -> dict:
    items = client.get("/api/approvals").json()["items"]
    assert items, "expected a pending approval"
    return items[0]


def decide(client, approval_id: int, action: str, note: str = "reviewed", modification=None):
    body = {"action": action, "note": note}
    if modification is not None:
        body["modification"] = modification
    return client.post(f"/api/approvals/{approval_id}/decision", json=body)

ROUTINE = "Need 5 wireless keyboard and mouse sets for the support team. Budget ₹20,000. Needed by next Friday."


def run_request(db, users, text, who="requester"):
    req = rs.create_request(db, users[who], text=text, fields=None, source="text", demo_faults=[])
    wf = rs.start_workflow(db, req, users[who], step_delay=0)
    wf_engine.run(db, wf.id)
    return wf


def play_vendor(db, wf, *, confirm=None, receipt=None, invoice=None):
    """Do what the vendor and the receiver do after a PO goes out, then let the workflow continue."""
    db.expire_all()
    po = fulfilment.po_for(db, wf)
    if fulfilment.state(db, wf)["can_confirm"]:
        fulfilment.record_confirmation(db, wf, actor="Vendor", source="vendor_portal", **{"eta_date": utcnow().date() + timedelta(days=1), **(confirm or {})})
        wf_engine.run(db, wf.id)
    fulfilment.record_receipt(db, wf, actor="Ananya Rao", **{"quantity": po.quantity, **(receipt or {})})
    bill = {"invoice_number": f"INV-{po.id}", "quantity": po.quantity, "unit_price": po.unit_price, "total": po.total, **(invoice or {})}
    fulfilment.record_invoice(db, wf, actor="Vendor", source="vendor_portal", **bill)
    wf_engine.run(db, wf.id)
    db.refresh(wf)
    return wf
