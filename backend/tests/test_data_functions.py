"""A second business function defined purely as data (a builder spec), with no Python workflow module."""
from app.core.config import settings
from app.models import BusinessFunction, WorkflowDefinitionRecord
from app.services import builder, seed

from tests.helpers import client_for


def test_expense_approval_is_seeded_as_an_active_data_function(db, users):
    f = db.query(BusinessFunction).filter_by(key="expense_approval").one()
    assert f.status == "active"
    d = db.query(WorkflowDefinitionRecord).filter_by(key="expense_approval").one()
    assert d.status == "published" and d.spec["function_key"] == "expense_approval"
    assert builder.build_definition(d).function_key == "expense_approval"


def test_seeding_is_idempotent_and_upgrades_existing_databases(db, users):
    from app.models import Organization

    org = db.query(Organization).first()
    db.query(WorkflowDefinitionRecord).delete()
    db.query(BusinessFunction).filter_by(key="expense_approval").delete()
    db.commit()
    seed.ensure_data_functions(db, org)
    seed.ensure_data_functions(db, org)
    assert db.query(BusinessFunction).filter_by(key="expense_approval").count() == 1
    assert db.query(WorkflowDefinitionRecord).filter_by(key="expense_approval").count() == 1


def test_function_endpoint_lists_the_definition(db, users):
    admin = client_for("admin")
    body = admin.get("/api/functions/expense_approval").json()
    assert body["definition"]["steps"][0]["type"] == "extract"
    assert admin.get("/api/functions/nope").status_code == 404
    assert any(f["key"] == "expense_approval" and f["status"] == "active" for f in admin.get("/api/functions").json())


def test_small_expense_completes_and_large_one_waits_for_a_manager(db, users):
    req = client_for("manager")
    admin = client_for("admin")
    did = admin.get("/api/functions/expense_approval").json()["definition"]["id"]
    small = req.post(f"/api/builder/definitions/{did}/run", json={"fields": {"item": "team lunch", "amount": 3200}}).json()
    big = req.post(f"/api/builder/definitions/{did}/run", json={"fields": {"item": "offsite", "amount": 48000}}).json()
    s, b = admin.get(f"/api/workflows/{small['id']}").json(), admin.get(f"/api/workflows/{big['id']}").json()
    assert s["function_key"] == "expense_approval" and s["status"] == "completed"
    assert b["function_key"] == "expense_approval" and b["status"] == "waiting_human"


def test_active_functions_and_the_data_ones_have_no_python_module(db, users):
    active = {f["key"] for f in client_for("admin").get("/api/functions").json() if f["status"] == "active"}
    assert active == {"procurement", "expense_approval", "it_access", "invoice_processing", "sourcing"}


def test_it_access_and_invoice_functions_route_correctly(db, users):
    admin, mgr = client_for("admin"), client_for("manager")
    it = admin.get("/api/functions/it_access").json()["definition"]["id"]
    inv = admin.get("/api/functions/invoice_processing").json()["definition"]["id"]
    ro = mgr.post(f"/api/builder/definitions/{it}/run", json={"text": "Need read-only access to the analytics dashboard"}).json()
    adm = mgr.post(f"/api/builder/definitions/{it}/run", json={"text": "Need admin access to production database"}).json()
    small = mgr.post(f"/api/builder/definitions/{inv}/run", json={"fields": {"amount": 12000}}).json()
    missing = mgr.post(f"/api/builder/definitions/{inv}/run", json={"fields": {"item": "consulting"}}).json()
    st = {k: admin.get(f"/api/workflows/{w['id']}").json()["status"] for k, w in
          {"ro": ro, "adm": adm, "small": small, "missing": missing}.items()}
    assert st["ro"] == "completed" and st["adm"] == "waiting_human" and st["small"] == "completed"
    assert st["missing"] not in ("completed",)  # blocked for review, never silently accepted


def test_notify_email_step_sends_through_the_email_adapter_and_records_delivery(db, users, monkeypatch):
    from app.integrations import adapters
    from tests.test_email_adapter import FakeSMTP

    FakeSMTP.sent, FakeSMTP.fail = [], None
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    admin, mgr = client_for("admin"), client_for("manager")
    did = admin.get("/api/functions/expense_approval").json()["definition"]["id"]
    wf = mgr.post(f"/api/builder/definitions/{did}/run", json={"fields": {"item": "team lunch", "amount": 3200}}).json()
    detail = admin.get(f"/api/workflows/{wf['id']}").json()
    assert detail["status"] == "completed"
    assert len(FakeSMTP.sent) == 1 and FakeSMTP.sent[0]["Subject"] == "Expense recorded"
    assert "team lunch" in FakeSMTP.sent[0].get_content()
    # the dry-run / test endpoint must never send mail
    FakeSMTP.sent.clear()
    admin.post("/api/builder/tests/run", json={"spec": db.query(WorkflowDefinitionRecord).filter_by(key="expense_approval").one().spec,
                                              "tests": [{"name": "t", "fields": {"item": "x", "amount": 10}, "expect": {"outcome": "auto"}}]})
    assert FakeSMTP.sent == []


def test_validation_rejects_a_bad_email_step():
    spec = {"steps": [{"id": "e", "type": "extract", "name": "Read"},
                      {"id": "n", "type": "notify", "name": "Tell", "message": "hi", "channel": "email", "to": "not-an-address"}]}
    assert any("'to' must be" in p for p in builder.validate_spec(spec))
    spec["steps"][1]["to"] = "requester"
    assert not builder.validate_spec(spec)
