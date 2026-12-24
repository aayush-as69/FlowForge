"""Two runs cannot spend the same budget, and a crashed process never strands its workflows."""
import threading
from datetime import timedelta

import pytest

from app.core import db as database
from app.core.config import settings
from app.core.db import utcnow
from app.integrations import native
from app.models import CostCenter, LedgerEntry, User, Workflow
from app.services import runner, seed

from tests.helpers import ROUTINE, run_request


@pytest.fixture()
def shared_db(db, tmp_path):
    """A database that several connections can use at once (the suite's in-memory SQLite has only one)."""
    if not str(database.engine.url).startswith("sqlite"):
        yield db
        return
    original = settings.database_url
    database.configure(f"sqlite:///{tmp_path / 'shared.db'}")
    database.init_db()
    session = database.SessionLocal()
    seed.seed_base(session)
    yield session
    session.close()
    database.engine.dispose()
    database.configure(original)


def test_concurrent_orders_cannot_exceed_the_budget(shared_db):
    org = shared_db.query(User).first().org_id
    native.cost_center(shared_db, org, "CC-RACE").annual_budget = 100_000
    shared_db.commit()
    barrier, results = threading.Barrier(8), []

    def buy(n):
        with database.SessionLocal() as s:
            barrier.wait()
            try:
                native.reserve_commitment(s, org, f"PO-R{n}", 30_000, "CC-RACE")
                s.commit()
                results.append("booked")
            except native.BudgetExceeded:
                s.rollback()
                results.append("refused")

    threads = [threading.Thread(target=buy, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["booked"] * 3 + ["refused"] * 5
    shared_db.expire_all()
    assert native.committed(shared_db, org, "CC-RACE") == 90_000


def test_an_order_that_does_not_fit_waits_for_a_manager_and_sends_nothing(db, users):
    from app.models import Approval, PurchaseOrder
    from app.services import approvals
    from app.workflows import engine

    native.cost_center(db, users["admin"].org_id, "CC-ENG-204", "Engineering").annual_budget = 1_000
    db.commit()
    wf = run_request(db, users, ROUTINE)
    db.refresh(wf)
    a = db.query(Approval).filter_by(workflow_id=wf.id, status="pending").one()
    assert wf.status == "waiting_human" and "₹1,000 left" in a.summary
    assert db.query(PurchaseOrder).count() == 0 and db.query(LedgerEntry).count() == 0
    # approving retries against the budget as it is now; it does not override it
    approvals.decide(db, a, users["manager"], "approve", "budget was raised", None)
    db.query(CostCenter).filter_by(code="CC-ENG-204").one().annual_budget = 500_000
    db.commit()
    engine.run(db, wf.id)
    db.refresh(wf)
    assert wf.status == "waiting_external"


def _crash(db, wf, lease):
    """The process died mid-step: the step is still 'running' and the dead process still owns the workflow."""
    wf.status, wf.runner_owner, wf.runner_lease_until = "running", "dead-process", utcnow() + lease
    db.commit()


def test_a_workflow_leased_by_a_dead_process_is_resumed_once_the_lease_runs_out(db, users):
    from app.services import requests as rs

    req = rs.create_request(db, users["requester"], text=ROUTINE, fields=None, source="text", demo_faults=[])
    wf = rs.start_workflow(db, req, users["requester"], step_delay=0)
    _crash(db, wf, timedelta(seconds=60))
    assert runner.resume_interrupted() == 0  # still owned: this is where start-up used to give up for good
    _crash(db, wf, timedelta(seconds=-1))
    assert runner.resume_interrupted() == 1
    db.refresh(wf)
    assert wf.status == "waiting_external" and wf.runner_owner is None


def test_the_sweeper_keeps_looking_after_start_up(db, monkeypatch):
    looks, enough = [], threading.Event()

    def look():
        looks.append(1)
        if len(looks) == 2:
            raise RuntimeError("database briefly away")
        if len(looks) >= 4:
            enough.set()
        return 0

    monkeypatch.setattr(settings, "sync_runner", False)
    monkeypatch.setattr(runner, "resume_interrupted", look)
    monkeypatch.setattr(runner, "SWEEP_SECONDS", 0.01)
    runner.start_sweeper()
    try:
        assert enough.wait(5)  # and one failed look does not end it
    finally:
        runner.stop_sweeper()
        runner._sweeper.join(5)


def test_a_recorded_answer_whose_resume_was_lost_is_picked_up(db, users):
    from app.services import fulfilment

    wf = run_request(db, users, ROUTINE)
    db.refresh(wf)
    fulfilment.record_confirmation(db, wf, actor="V", source="vendor_portal", eta_date=utcnow().date())
    db.get(Workflow, wf.id).status = "waiting_external"  # crashed between waking the step and marking the workflow
    db.commit()
    assert wf.id in runner.interrupted_ids()
