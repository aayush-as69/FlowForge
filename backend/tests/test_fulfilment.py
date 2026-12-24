"""After the purchase order: vendor answers, deliveries and invoices are real inputs, and the workflow waits for them."""
from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.models import Approval, ErpDocument, GoodsReceipt, LedgerEntry, PurchaseOrder, VendorConfirmation, VendorInvoice, Workflow
from app.services import approvals, fulfilment
from app.workflows import engine

from fastapi.testclient import TestClient
from app.main import app
from tests.helpers import ROUTINE, client_for, play_vendor, run_request

MONITORS = "Need 4 27-inch monitors for the platform team. Budget ₹1,40,000. Required by next Thursday."


@pytest.fixture()
def order(db, users):
    wf = run_request(db, users, ROUTINE)
    db.refresh(wf)
    return wf


def tomorrow():
    return (utcnow().date() + timedelta(days=1)).isoformat()


def po_of(db, wf):
    return db.query(PurchaseOrder).filter_by(workflow_id=wf.id).one()


def portal(db, wf):
    """A visitor with no account, holding only the link."""
    return TestClient(app, raise_server_exceptions=False), "/api/vendor-portal/" + fulfilment.vendor_path(po_of(db, wf)).rsplit("/", 1)[1]


def bill(po, **changes):
    return {"invoice_number": "INV-1", "quantity": po.quantity, "unit_price": po.unit_price, "total": po.total, **changes}


def pending(db, wf):
    return db.query(Approval).filter_by(workflow_id=wf.id, status="pending").one()


def test_nothing_is_confirmed_received_or_invoiced_until_somebody_says_so(db, order):
    assert order.status == "waiting_external" and order.current_step_key == "fulfillment"
    engine.run(db, order.id)  # running it again does not invent an answer
    db.refresh(order)
    assert order.status == "waiting_external" and po_of(db, order).expected_delivery is None
    assert [db.query(m).count() for m in (VendorConfirmation, GoodsReceipt, VendorInvoice)] == [0, 0, 0]


def test_the_vendor_and_the_requester_complete_an_order_over_http(db, order):
    vendor, url = portal(db, order)
    seen = vendor.get(url).json()
    assert seen["can_confirm"] and not seen["can_invoice"] and "vendor_path" not in seen
    assert vendor.post(f"{url}/confirm", json={"eta_date": tomorrow(), "reference": "SO-9"}).status_code == 200
    db.expire_all()
    assert order.status == "waiting_external" and order.current_step_key == "verification"
    assert vendor.post(f"{url}/confirm", json={"eta_date": tomorrow()}).status_code == 409

    requester = client_for("requester")
    view = requester.get(f"/api/workflows/{order.id}").json()["fulfilment"]
    assert view["can_receive"] and not view["can_invoice"] and view["vendor_path"] is None  # the link acts as the vendor
    assert requester.post(f"/api/workflows/{order.id}/invoice", json=bill(po_of(db, order))).status_code == 403
    assert requester.post(f"/api/workflows/{order.id}/goods-receipt", json={"quantity": 5}).status_code == 200
    db.expire_all()
    assert order.status == "waiting_external"  # still no invoice
    assert vendor.post(f"{url}/invoice", json=bill(po_of(db, order))).status_code == 200
    db.expire_all()
    assert order.status == "completed", order.error
    assert po_of(db, order).status == "fulfilled" and order.outcome_data["invoice_number"] == "INV-1"
    assert vendor.post(f"{url}/invoice", json=bill(po_of(db, order))).status_code == 409


def test_a_vendor_link_only_opens_its_own_order(db, users, order):
    vendor, url = portal(db, order)
    other = run_request(db, users, ROUTINE)
    mine, theirs = url.rsplit("/", 1)[1], portal(db, other)[1].rsplit("/", 1)[1]
    forged = theirs.split("-")[0] + "-" + mine.split("-")[1]
    for token in (forged, mine[:-1], mine.split("-")[0], "x", "1-é", "9" * 30 + "-a"):
        assert vendor.get(f"/api/vendor-portal/{token}").status_code == 404, token


def test_another_tenants_staff_and_other_requesters_cannot_record_a_delivery(db, order):
    r = client_for("karthik").post(f"/api/workflows/{order.id}/goods-receipt", json={"quantity": 5})
    assert r.status_code == 404
    assert client_for("auditor").post(f"/api/workflows/{order.id}/goods-receipt", json={"quantity": 5}).status_code == 403


@pytest.mark.parametrize("changes, receipt, expected", [
    ({"unit_price": "+100"}, {}, "Invoiced unit price"),
    ({"total": "+1"}, {}, "Invoice total"),
    ({}, {"quantity": 3}, "Received quantity"),
    ({}, {"condition_ok": False, "note": "two boxes crushed"}, "Condition of the goods"),
])
def test_a_difference_between_order_delivery_and_invoice_goes_to_a_manager(db, order, changes, receipt, expected):
    po = po_of(db, order)
    invoice = {k: getattr(po, k) + int(v) for k, v in changes.items()}
    play_vendor(db, order, receipt=receipt, invoice=invoice)
    assert order.status == "waiting_human"
    a = pending(db, order)
    assert a.assigned_role == "manager" and expected in a.reason


def test_a_corrected_invoice_withdraws_the_review_and_completes_the_order(db, order):
    po = po_of(db, order)
    play_vendor(db, order, invoice={"unit_price": po.unit_price + 100, "total": po.total + 500})
    review = pending(db, order)
    vendor, url = portal(db, order)
    assert vendor.post(f"{url}/invoice", json=bill(po, invoice_number="INV-1A")).status_code == 200
    db.expire_all()
    assert order.status == "completed" and db.get(Approval, review.id).status == "superseded"


def test_accepting_a_difference_covers_that_invoice_only(db, users, order):
    po = po_of(db, order)
    play_vendor(db, order, invoice={"total": po.total + 500})
    approvals.decide(db, pending(db, order), users["manager"], "approve", "agreed freight", None)
    # before the workflow continues, a different invoice arrives
    fulfilment.record_invoice(db, order, actor="Vendor", source="vendor_portal", **bill(po, invoice_number="INV-2", total=po.total + 9_000))
    engine.run(db, order.id)
    db.refresh(order)
    assert order.status == "waiting_human"
    approvals.decide(db, pending(db, order), users["manager"], "approve", "ok", None)
    engine.run(db, order.id)
    db.refresh(order)
    assert order.status == "completed"
    ledger = db.query(LedgerEntry).filter_by(kind="invoice", po_number=po.po_number).one()
    assert ledger.matched is False and ledger.variance == 9_000  # the ledger still says it did not match


def test_an_invoice_number_cannot_be_billed_twice(db, users, order):
    play_vendor(db, order, invoice={"invoice_number": "INV-77"})
    second = run_request(db, users, ROUTINE)
    db.refresh(second)
    assert po_of(db, second).vendor_id == po_of(db, order).vendor_id
    fulfilment.record_confirmation(db, second, actor="V", source="vendor_portal", eta_date=utcnow().date())
    with pytest.raises(fulfilment.FulfilmentError, match="already been used"):
        fulfilment.record_invoice(db, second, actor="V", source="vendor_portal", **bill(po_of(db, second), invoice_number="INV-77"))


def test_a_refusal_moves_the_order_to_another_vendor_and_kills_the_first_link(db, users):
    wf = run_request(db, users, MONITORS)
    approvals.decide(db, pending(db, wf), users["manager"], "approve", None, None)
    engine.run(db, wf.id)
    db.refresh(wf)
    po = po_of(db, wf)
    first, (vendor, old_url) = po.vendor_id, portal(db, wf)
    assert vendor.post(f"{old_url}/decline", json={"reason": "out of stock"}).status_code == 200
    db.expire_all()
    assert wf.status == "waiting_human" and wf.context["selected"]["vendor_id"] != first  # the substitute needs its own approval
    approvals.decide(db, pending(db, wf), users["manager"], "approve", None, None)
    engine.run(db, wf.id)
    db.expire_all()
    assert po.vendor_id != first and po.status == "issued" and vendor.get(old_url).status_code == 404
    erp = db.query(ErpDocument).filter_by(po_number=po.po_number).one()
    booked = db.query(LedgerEntry).filter_by(kind="commitment", po_number=po.po_number).one()
    assert (erp.vendor_id, erp.amount, booked.amount) == (po.vendor_id, po.total, po.total)  # both follow the new vendor
    assert play_vendor(db, wf).status == "completed"


def test_a_late_delivery_date_is_reviewed_when_it_is_promised(db, users, order):
    late = order.request.required_date + timedelta(days=5)
    fulfilment.record_confirmation(db, order, actor="V", source="vendor_portal", eta_date=late)
    engine.run(db, order.id)
    db.refresh(order)
    assert order.status == "waiting_human" and "Late delivery" in pending(db, order).title
    approvals.decide(db, pending(db, order), users["manager"], "approve", "can wait", None)
    engine.run(db, order.id)
    assert play_vendor(db, order).status == "completed"


def test_input_that_lands_while_the_step_is_pausing_is_not_missed(db, order, users, monkeypatch):
    """The vendor confirms after the step looked for the answer and before the pause was saved."""
    wf = run_request(db, users, ROUTINE)
    db.refresh(wf)
    step = next(s for s in engine.steps_of(db, wf) if s.key == "fulfillment")
    step.status, wf.status = "running", "running"
    db.commit()
    assert fulfilment.record_confirmation(db, wf, actor="V", source="vendor_portal", eta_date=utcnow().date()) is False  # nobody to wake
    step.status = "pending"
    db.commit()
    real, calls = fulfilment.confirmation, []

    def blind_once(*a):
        calls.append(1)
        return None if len(calls) == 1 else real(*a)

    monkeypatch.setattr(fulfilment, "confirmation", blind_once)
    engine.run(db, wf.id)
    db.refresh(wf)
    assert wf.current_step_key == "verification"


def test_cancelling_gives_the_budget_back_unless_goods_have_arrived(db, users, order):
    po = po_of(db, order)
    entry = db.query(LedgerEntry).filter_by(po_number=po.po_number).one()
    assert entry.kind == "commitment"
    engine.cancel(db, order, "Meera Iyer", "not needed")
    db.expire_all()
    assert entry.kind == "released" and po.status == "cancelled"
    assert db.query(ErpDocument).filter_by(po_number=po.po_number).one().status == "cancelled"
    vendor, url = portal(db, order)
    assert vendor.post(f"{url}/confirm", json={"eta_date": tomorrow()}).status_code == 409

    second = run_request(db, users, ROUTINE)
    fulfilment.record_confirmation(db, second, actor="V", source="vendor_portal", eta_date=utcnow().date())
    fulfilment.record_receipt(db, second, actor="A", quantity=5)
    engine.cancel(db, db.get(Workflow, second.id), "Meera Iyer", "dispute")
    assert db.query(LedgerEntry).filter_by(po_number=po_of(db, second).po_number).one().kind == "commitment"
