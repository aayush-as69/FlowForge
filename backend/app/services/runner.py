"""Background execution with renewable, database-backed workflow ownership leases."""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import exists

from app.core import db as database
from app.core import tracing
from app.core.config import settings
from app.core.db import utcnow
from app.models import Workflow, WorkflowStep
from app.workflows import engine as wf_engine

log = logging.getLogger("flowforge.runner")
_executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="wf")
# A crashed process cannot release its leases, so nobody can resume its workflows until they expire. The lease is kept short
# and renewed often, and the sweeper below picks the work up once it has run out.
LEASE_SECONDS = 120
HEARTBEAT_SECONDS = 30
SWEEP_SECONDS = 30
_queued: set[int] = set()  # submitted here and not finished yet, so a sweep never queues the same workflow twice
_queued_lock = threading.Lock()
_sweeper: threading.Thread | None = None
_sweeper_stop = threading.Event()


def _claim(workflow_id: int, owner: str) -> bool:
    session = database.SessionLocal()
    try:
        now = utcnow()
        lease_until = now + timedelta(seconds=LEASE_SECONDS)
        updated = (session.query(Workflow)
                   .filter(Workflow.id == workflow_id,
                           Workflow.status.notin_(["completed", "cancelled"]),
                           (Workflow.runner_lease_until.is_(None) | (Workflow.runner_lease_until < now)))
                   .update({"runner_owner": owner, "runner_lease_until": lease_until}, synchronize_session=False))
        session.commit()
        return updated == 1
    finally:
        session.close()


def _renew_lease(workflow_id: int, owner: str) -> bool:
    session = database.SessionLocal()
    try:
        updated = (session.query(Workflow)
                   .filter(Workflow.id == workflow_id, Workflow.runner_owner == owner,
                           Workflow.status.notin_(["completed", "cancelled"]))
                   .update({"runner_lease_until": utcnow() + timedelta(seconds=LEASE_SECONDS)},
                           synchronize_session=False))
        session.commit()
        return updated == 1
    finally:
        session.close()


def _heartbeat(workflow_id: int, owner: str, stop: threading.Event) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            if not _renew_lease(workflow_id, owner):
                log.warning("workflow %s lease no longer owned by this runner", workflow_id)
                return
        except Exception:
            log.exception("workflow %s lease heartbeat failed", workflow_id)


def _release(workflow_id: int, owner: str) -> None:
    session = database.SessionLocal()
    try:
        session.query(Workflow).filter(Workflow.id == workflow_id, Workflow.runner_owner == owner).update(
            {"runner_owner": None, "runner_lease_until": None}, synchronize_session=False)
        session.commit()
    finally:
        session.close()


def _run(workflow_id: int) -> None:
    owner = uuid.uuid4().hex
    if not _claim(workflow_id, owner):
        return
    stop_heartbeat = threading.Event()
    heartbeat = threading.Thread(target=_heartbeat, args=(workflow_id, owner, stop_heartbeat),
                                 name=f"wf-lease-{workflow_id}", daemon=True)
    heartbeat.start()
    session = database.SessionLocal()
    try:
        wf_engine.run(session, workflow_id)
    except Exception:  # noqa: BLE001
        log.exception("workflow %s crashed", workflow_id)
        # The engine's own run_finished event (status "crashed") carries the run's trace id; this one marks the runner's cleanup.
        tracing.event("runner.crashed", logging.ERROR, workflow_id=workflow_id, owner=owner)
        session.rollback()
        wf = session.get(Workflow, workflow_id)
        if wf is not None and wf.status not in ("completed", "cancelled"):
            wf.status = "failed"
            wf.error = "Runner crashed unexpectedly; use Retry to resume from the last persisted state."
            session.commit()
    finally:
        session.close()
        stop_heartbeat.set()
        heartbeat.join(timeout=2)
        _release(workflow_id, owner)


def submit(workflow_id: int) -> None:
    if settings.sync_runner:
        _run(workflow_id)
        return
    _executor.submit(_run, workflow_id)


def _submit_once(workflow_id: int) -> None:
    """Submit for a sweep: skipped while an earlier sweep's submission is still queued or running."""
    with _queued_lock:
        if workflow_id in _queued:
            return
        _queued.add(workflow_id)

    def work():
        try:
            _run(workflow_id)
        finally:
            with _queued_lock:
                _queued.discard(workflow_id)

    _executor.submit(work)


def interrupted_ids() -> list[int]:
    """Workflows that should be moving but that no live runner owns."""
    session = database.SessionLocal()
    try:
        unowned = Workflow.runner_lease_until.is_(None) | (Workflow.runner_lease_until < utcnow())
        # A crash between recording a decision (or a vendor's reply) and resuming leaves the workflow marked as waiting
        # although none of its steps is.
        still_waiting = exists().where(WorkflowStep.workflow_id == Workflow.id,
                                       WorkflowStep.status.in_(["waiting_human", "waiting_external"]))
        stalled = Workflow.status.in_(["running", "pending"]) | (
            Workflow.status.in_(["waiting_human", "waiting_external"]) & ~still_waiting)
        return [i for (i,) in session.query(Workflow.id).filter(unowned, stalled).order_by(Workflow.id)]
    finally:
        session.close()


def resume_interrupted() -> int:
    ids = interrupted_ids()
    for wid in ids:
        if settings.sync_runner:
            submit(wid)
        else:
            _submit_once(wid)
    return len(ids)


def _sweep_loop() -> None:
    while not _sweeper_stop.is_set():
        try:
            n = resume_interrupted()
            if n:
                log.info("resuming %s interrupted workflow(s)", n)
        except Exception:
            log.exception("recovery sweep failed; trying again in %ss", SWEEP_SECONDS)
        _sweeper_stop.wait(SWEEP_SECONDS)


def start_sweeper() -> None:
    """Look for interrupted workflows now and every SWEEP_SECONDS.

    One look at start-up is not enough: a workflow whose previous process has just died still holds that process's lease,
    and it would be passed over and then never looked at again."""
    global _sweeper
    if settings.sync_runner or (_sweeper is not None and _sweeper.is_alive()):
        return
    _sweeper_stop.clear()
    _sweeper = threading.Thread(target=_sweep_loop, name="wf-sweeper", daemon=True)
    _sweeper.start()


def stop_sweeper() -> None:
    _sweeper_stop.set()
