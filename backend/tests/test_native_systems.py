"""FlowForge-native systems of record: ERP, accounting, CRM, HR, document storage and vendor orders are real, persistent and idempotent."""
from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.integrations import adapters
from app.integrations.adapters import (
    NATIVE_KEYS, AccountingAdapter, CRMAdapter, DocumentStorageAdapter, ERPAdapter, HRAdapter, IntegrationTimeout, VendorDBAdapter,
)
from app.models import (
    CostCenter, Employee, ErpDocument, Integration, LedgerEntry, Organization, PurchaseOrder, Stakeholder, StoredDocument, Vendor,
    VendorConfirmation,
)
from app.services import seed

from tests.helpers import ROUTINE, run_request


@pytest.fixture()
def org(db, users):
    return users["admin"].org_id


def test_erp_posts_once_per_purchase_order_and_picks_the_gl_account_from_the_category(db, org):
    erp = ERPAdapter(db, org)
    first = erp.create_purchase_order({"po_number": "PO-1", "vendor_id": 1, "total": 90_000, "category": "laptop"})
    again = erp.create_purchase_order({"po_number": "PO-1", "vendor_id": 1, "total": 90_000, "category": "laptop"}, idempotency_key="k2")
    assert first["erp_ref"] == again["erp_ref"] == "ERP-PO-1" and first["gl_account"] == "5010-IT-HARDWARE"
    assert db.query(ErpDocument).filter_by(org_id=org, po_number="PO-1").count() == 1
    assert erp.create_purchase_order({"po_number": "PO-2", "total": 1, "category": "furniture"})["gl_account"] == "5040-OFFICE-FURNITURE"
    assert erp.create_purchase_order({"po_number": "PO-3", "total": 1})["gl_account"] == "5900-GENERAL-PURCHASES"


def test_erp_demo_fault_still_raises_a_timeout(db, org):
    with pytest.raises(IntegrationTimeout):
        ERPAdapter(db, org).create_purchase_order({"po_number": "PO-9", "total": 1}, simulate_timeout=True)
    assert db.query(ErpDocument).filter_by(po_number="PO-9").count() == 0  # a failed post leaves nothing behind


def test_a_commitment_lowers_the_cost_centres_remaining_budget_and_is_not_double_booked(db, org):
    acc = AccountingAdapter(db, org)
    before = acc.check_budget(100_000, "CC-ENG-204")
    assert before["available"] and before["annual_budget"] == 4_800_000 and before["remaining"] == 4_700_000
    acc.reserve_commitment("PO-1", 100_000, cost_center="CC-ENG-204")
    acc.reserve_commitment("PO-1", 100_000, cost_center="CC-ENG-204")  # a retried step
    assert db.query(LedgerEntry).filter_by(org_id=org, kind="commitment", po_number="PO-1").count() == 1
    after = acc.check_budget(100_000, "CC-ENG-204")
    assert after["committed"] == 100_000 and after["remaining"] == 4_600_000


def test_budget_is_refused_once_the_cost_centre_is_exhausted(db, org):
    acc = AccountingAdapter(db, org)
    acc.reserve_commitment("PO-big", 4_700_000, cost_center="CC-ENG-204")
    assert acc.check_budget(100_000, "CC-ENG-204")["available"] is True
    assert acc.check_budget(100_001, "CC-ENG-204")["available"] is False
    assert db.query(CostCenter).filter_by(org_id=org, code="CC-ENG-204").one().annual_budget == 4_800_000


def test_an_unknown_cost_centre_is_created_with_the_default_budget(db, org):
    out = AccountingAdapter(db, org).check_budget(1_000, "CC-NEW-9")
    assert out["cost_center"] == "CC-NEW-9" and out["annual_budget"] == 4_800_000
    assert db.query(CostCenter).filter_by(org_id=org, code="CC-NEW-9").count() == 1


def test_invoice_match_compares_with_the_erp_po_and_a_rerun_clears_the_demo_variance(db, org):
    ERPAdapter(db, org).create_purchase_order({"po_number": "PO-7", "total": 100_000})
    acc = AccountingAdapter(db, org)
    bad = acc.match_invoice("PO-7", 999, simulate_mismatch=True)
    assert bad["matched"] is False and bad["po_total"] == 100_000 and bad["variance"] == 4_300 and bad["invoice_total"] == 104_300
    good = acc.match_invoice("PO-7", 999)  # the fault is consumed once; the retry matches
    assert good["matched"] is True and good["variance"] == 0 and good["invoice_ref"] == bad["invoice_ref"]
    assert db.query(LedgerEntry).filter_by(org_id=org, kind="invoice", po_number="PO-7").count() == 1


def test_crm_returns_the_directory_record_and_remembers_it(db, org, users):
    crm = CRMAdapter(db, org)
    me = users["requester"]
    out = crm.get_stakeholder(me.name, me.email)
    assert out["department"] == "Engineering" and out["cost_center"] == "CC-ENG-204" and out["manager"] == "Meera Iyer"
    crm.get_stakeholder(me.name, me.email)
    assert db.query(Stakeholder).filter_by(org_id=org, email=me.email).count() == 1


def test_crm_creates_a_general_record_for_an_unknown_requester(db, org):
    out = CRMAdapter(db, org).get_stakeholder("Walk In", "walkin@elsewhere.test")
    assert out["department"] == "General" and out["cost_center"] == "CC-GENERAL" and out["name"] == "Walk In"


def test_hr_verifies_a_new_hire_against_a_stored_joiner(db, org):
    hr = HRAdapter(db, org)
    ok = hr.verify_new_hire("Ananya Rao", "laptop for a new employee joining next Monday")
    assert ok["verified"] is True and "HRIS #NH-" in ok["record"]["employee"] and ok["record"]["equipment_status"] == "none issued"
    assert db.query(Employee).filter_by(org_id=org, status="pending_joiner").count() == 1
    no = hr.verify_new_hire("Ananya Rao", "replace a broken keyboard")
    assert no == {"verified": False, "record": None}


def test_hr_adds_a_new_joiner_once_the_last_one_has_started(db, org):
    hr = HRAdapter(db, org)
    hr.verify_new_hire("x", "new hire")
    row = db.query(Employee).filter_by(org_id=org).one()
    row.start_date = utcnow().date() - timedelta(days=1)
    db.flush()
    out = hr.verify_new_hire("x", "new hire")
    assert out["verified"] is True and out["record"]["employee"] != f"{row.name} (HRIS #{row.employee_no})"
    assert db.query(Employee).filter_by(org_id=org).count() == 2


def test_documents_are_stored_read_back_and_deduplicated(db, org):
    store = DocumentStorageAdapter(db, org)
    a = store.store("PO-1.pdf", "PO-1|laptop|1|90000")
    b = store.store("PO-1.pdf", "PO-1|laptop|1|90000")
    c = store.store("PO-1.pdf", "changed")
    assert a["ref"] == b["ref"] != c["ref"] and a["bytes"] == len("PO-1|laptop|1|90000")
    assert store.read(a["ref"]) == "PO-1|laptop|1|90000" and store.read("doc://nope") is None
    assert db.query(StoredDocument).filter_by(org_id=org).count() == 2


def test_documents_are_not_readable_across_organisations(db, org):
    other = Organization(name="Other tenant")
    db.add(other)
    db.flush()
    ref = DocumentStorageAdapter(db, org).store("secret.txt", "mine")["ref"]
    assert DocumentStorageAdapter(db, other.id).read(ref) is None


def test_vendor_order_confirmation_is_persisted_once(db, org):
    vendor = db.query(Vendor).filter_by(org_id=org).first()
    adapter = VendorDBAdapter(db, org)
    first = adapter.confirm_order("PO-5", vendor.id)
    again = adapter.confirm_order("PO-5", vendor.id)
    assert first["confirmation"] == again["confirmation"] and first["eta_days"] == vendor.delivery_days
    assert db.query(VendorConfirmation).filter_by(org_id=org, po_number="PO-5").count() == 1


def test_native_adapters_report_real_health_and_a_missing_database_is_tolerated(db, org):
    for cls in (ERPAdapter, AccountingAdapter, HRAdapter, CRMAdapter, VendorDBAdapter, DocumentStorageAdapter):
        info = cls(db, org).health()
        assert info["ok"] is True and info["latency_ms"] >= 1
    assert ERPAdapter(None).health()["ok"] is True


def test_the_integrations_are_live_and_no_longer_labelled_simulated(db, org):
    rows = {i.key: i for i in db.query(Integration).filter_by(org_id=org)}
    for key in NATIVE_KEYS:
        assert rows[key].mode == "live" and "(simulated)" not in rows[key].provider, key
    assert rows["erp"].provider == "FlowForge ERP (system of record)"
    for key in NATIVE_KEYS:
        adapters.check_health(db, rows[key])
    assert all(rows[k].mode == "live" and rows[k].status == "connected" for k in NATIVE_KEYS)
    assert rows["market_intel"].mode == "mock" and rows["people_data"].mode == "mock"  # these still need their API keys


def test_existing_organisations_are_upgraded_from_the_simulated_labels(db, org):
    erp = db.query(Integration).filter_by(org_id=org, key="erp").one()
    erp.provider, erp.mode = "SAP S/4HANA (simulated)", "mock"
    db.commit()
    seed.ensure_integrations(db, db.get(Organization, org))
    db.refresh(erp)
    assert erp.mode == "live" and erp.provider == "FlowForge ERP (system of record)"


def test_a_procurement_run_writes_to_every_system_of_record(db, users, org):
    wf = run_request(db, users, ROUTINE)
    po = db.query(PurchaseOrder).filter_by(workflow_id=wf.id).one()
    assert po.erp_ref and po.accounting_ref
    erp = db.query(ErpDocument).filter_by(org_id=org, po_number=po.po_number).one()
    ledger = db.query(LedgerEntry).filter_by(org_id=org, kind="commitment", po_number=po.po_number).one()
    assert erp.reference == po.erp_ref and ledger.reference == po.accounting_ref and ledger.amount == po.total
    assert ledger.cost_center == "CC-ENG-204" and erp.gl_account == "5010-IT-HARDWARE"
    assert db.query(VendorConfirmation).filter_by(org_id=org, po_number=po.po_number).count() == 1
    assert db.query(StoredDocument).filter_by(org_id=org).count() >= 1
    committed = adapters.AccountingAdapter(db, org).check_budget(0, "CC-ENG-204")["committed"]
    assert committed == po.total
