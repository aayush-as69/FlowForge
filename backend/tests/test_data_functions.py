"""A second business function defined purely as data (a builder spec), with no Python workflow module."""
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
