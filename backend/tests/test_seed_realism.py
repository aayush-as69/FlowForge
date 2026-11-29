"""Seeded demo history should look like a real review queue, not instant approvals."""
from app.core.db import utcnow
from app.models import Approval, Workflow
from app.services import analytics, seed


def test_seeded_approvals_have_realistic_waits_and_nothing_is_in_the_future(db, users):
    seed.seed_history(db, count=14)
    now = utcnow()
    decided = db.query(Approval).filter(Approval.decided_at.isnot(None)).all()
    assert decided
    waits = [(a.decided_at - a.created_at).total_seconds() / 60 for a in decided]
    assert min(waits) > 1 and max(waits) > 30  # not instantaneous, and some reviews take a while
    for a in decided:
        assert a.decided_at <= now.replace(tzinfo=a.decided_at.tzinfo)
    for wf in db.query(Workflow).filter(Workflow.completed_at.isnot(None)):
        assert wf.completed_at >= wf.created_at
        assert wf.completed_at <= now.replace(tzinfo=wf.completed_at.tzinfo)
    org_id = db.query(Workflow).first().org_id
    out = analytics.overview(db, org_id, 30, None)
    rows = out["approval_latency"]["by_role"] if "by_role" in out["approval_latency"] else out["approval_latency"]
    assert rows
