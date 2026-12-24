"""Demo runs stay inside the caller's organisation; login timing; dashboard numbers and query counts."""
import statistics

from sqlalchemy import event

from app.core import db as database
from app.models import Approval, Organization, User, Workflow
from app.services import dashboard, seed
from app.core.security import hash_password

from tests.helpers import client_for


def _second_org_manager(db):
    org = Organization(name="Other Co")
    db.add(org)
    db.flush()
    mgr = User(org_id=org.id, name="Other Manager", email="boss@other.test", role="manager", is_active=True,
               password_hash=hash_password("Other-Pass-12345"))
    db.add(mgr)
    db.commit()
    return org, mgr


def _login(email, password):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app, base_url="http://testserver")
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def test_demo_run_never_creates_data_in_another_organisation(db):
    org_b, _ = _second_org_manager(db)
    other = _login("boss@other.test", "Other-Pass-12345")
    r = other.post("/api/functions/procurement/demo", json={"scenario": "routine"})
    assert r.status_code == 202, r.text
    with database.SessionLocal() as s:
        wf = s.get(Workflow, r.json()["workflow_id"])
        assert wf.org_id == org_b.id
        assert s.get(User, wf.request.requester_id).org_id == org_b.id
        assert all(s.get(Workflow, a.workflow_id).org_id == org_b.id for a in s.query(Approval).filter(Approval.workflow_id == wf.id))
        assert r.json()["requester"] == "Other Manager"  # fell back to the caller, never to the demo org's requester


def test_demo_run_uses_the_demo_requester_of_the_callers_own_org(db):
    r = client_for("manager").post("/api/functions/procurement/demo", json={"scenario": "routine"})
    assert r.status_code == 202
    assert r.json()["requester"]  # org 1 has its own demo requester


def test_login_checks_a_password_hash_even_for_unknown_accounts(db, monkeypatch):
    from app.api import auth
    seen = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda p, h: (seen.append(h), real(p, h))[1])
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "nobody@nowhere.test", "password": "whatever-1234"}).status_code == 401
    assert len(seen) == 1 and seen[0].startswith("$2")


def test_dashboard_numbers_match_a_straightforward_python_calculation(db):
    seed.seed_history(db)
    completed = db.query(Workflow).filter(Workflow.org_id == 1, Workflow.status == "completed").all()
    human = {a.workflow_id for a in db.query(Approval).filter(Approval.status != "pending")}
    durations = [(w.completed_at - w.started_at).total_seconds() for w in completed if w.completed_at and w.started_at]
    m = dashboard.summary(db, 1)["metrics"]
    assert m["completed_total"] == len(completed)
    assert m["automation_rate"] == round(len([w for w in completed if w.id not in human]) / len(completed) * 100)
    assert m["avg_duration_s"] == round(statistics.mean(durations), 1)
    ex = dashboard.observability(db, 1, {"requests": 0})["workflow_execution"]
    assert ex["completed"] == len(completed)
    assert ex["p95_duration_s"] == round(sorted(durations)[int(len(durations) * 0.95) - 1], 1)
    assert sum(p["completed"] for p in dashboard.summary(db, 1)["throughput"]) <= len(completed)


def test_dashboard_never_loads_workflow_rows_in_bulk(db):
    seed.seed_history(db)
    statements = []
    listener = lambda conn, cur, stmt, *a: statements.append(stmt)  # noqa: E731
    event.listen(database.engine, "before_cursor_execute", listener)
    try:
        dashboard.summary(db, 1)
    finally:
        event.remove(database.engine, "before_cursor_execute", listener)
    full_row_loads = [s for s in statements if "FROM workflows" in s and "workflows.title" in s and "LIMIT" not in s.upper()]
    assert not full_row_loads, full_row_loads


def test_functions_endpoint_uses_a_constant_number_of_queries(db):
    statements = []
    listener = lambda conn, cur, stmt, *a: statements.append(stmt)  # noqa: E731
    admin = client_for("admin")
    event.listen(database.engine, "before_cursor_execute", listener)
    try:
        r = admin.get("/api/functions")
    finally:
        event.remove(database.engine, "before_cursor_execute", listener)
    assert r.status_code == 200 and r.json()
    assert len([s for s in statements if "FROM workflows" in s]) <= 1


def test_api_stats_and_throughput_aggregated_in_sql_match_python(db):
    from datetime import timedelta

    from app.core.db import utcnow
    from app.models import ApiMetric

    seed.seed_history(db)
    rows = [(200, 10), (200, 20), (404, 30), (200, 40), (500, 50), (200, 60), (403, 70)]
    for i, (code, ms) in enumerate(rows):
        db.add(ApiMetric(path=f"/api/x{i}", status_code=code, duration_ms=ms, org_id=1))
    other = Organization(name="Other tenant")
    db.add(other)
    db.flush()
    db.add(ApiMetric(path="/api/other-tenant", status_code=500, duration_ms=999, org_id=other.id))
    db.commit()
    s = dashboard.api_stats(db, 1)
    lat = sorted(ms for _, ms in rows)
    assert s["requests"] == len(rows) and s["errors_4xx"] == 2 and s["errors_5xx"] == 1
    assert s["p50_ms"] == lat[len(lat) // 2] and s["p95_ms"] == lat[int(len(lat) * 0.95) - 1]
    assert [f["path"] for f in s["recent_failures"]] == ["/api/x6", "/api/x4", "/api/x2"]  # newest first, own tenant only
    assert dashboard.api_stats(db, 3) == {"requests": 0, "errors_4xx": 0, "errors_5xx": 0, "p50_ms": None, "p95_ms": None, "recent_failures": []}

    start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    expected: dict[str, int] = {}
    for w in db.query(Workflow).filter(Workflow.org_id == 1, Workflow.status == "completed", Workflow.completed_at >= start_of_day - timedelta(days=6)):
        key = w.completed_at.date().isoformat()
        expected[key] = expected.get(key, 0) + 1
    got = {p["date"]: p["completed"] for p in dashboard.summary(db, 1)["throughput"]}
    assert {k: v for k, v in got.items() if v} == expected


def test_requester_dashboard_lists_only_their_own_workflows_and_activity(db, users):
    from tests.helpers import ROUTINE, add_user, play_vendor, run_request

    mine = play_vendor(db, run_request(db, users, ROUTINE))  # started by the seeded "requester"
    theirs = run_request(db, users, ROUTINE, who="karthik")
    other_pw = add_user(db, org_id=users["requester"].org_id, email="newbie@flowforge.demo", role="requester")

    owner = client_for("requester").get("/api/dashboard/summary").json()
    owner_ids = {a["workflow_id"] for a in owner["recent_activity"]}
    assert mine.id in owner_ids and theirs.id not in owner_ids
    assert all(w["id"] != theirs.id for w in owner["active"])

    newbie = client_for("newbie@flowforge.demo", other_pw)
    summary = newbie.get("/api/dashboard/summary").json()
    assert summary["active"] == [] and summary["recent_activity"] == []
    assert summary["metrics"]["completed_total"] >= 1  # org-wide counts are still shown
    assert newbie.get("/api/functions/procurement").json()["recent"] == []

    # staff still see the whole organisation
    admin_recent = {w["id"] for w in client_for("admin").get("/api/functions/procurement").json()["recent"]}
    assert {mine.id, theirs.id} <= admin_recent


def test_workflow_list_loads_steps_in_a_constant_number_of_queries(db):
    seed.seed_history(db)
    admin = client_for("admin")
    statements = []
    listener = lambda conn, cur, stmt, *a: statements.append(stmt)  # noqa: E731
    event.listen(database.engine, "before_cursor_execute", listener)
    try:
        r = admin.get("/api/workflows?page_size=100")
    finally:
        event.remove(database.engine, "before_cursor_execute", listener)
    assert r.status_code == 200 and len(r.json()["items"]) > 5
    assert len([s for s in statements if "FROM workflow_steps" in s]) <= 1
