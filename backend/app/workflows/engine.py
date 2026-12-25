"""Reusable workflow engine.

A workflow = ordered steps with state, conditions (skips), actions (handlers), exceptions, approvals and
completion criteria. State is persisted after every transition, so a workflow can be resumed after
an interruption (see runner.resume_interrupted)."""
from __future__ import annotations

import logging
import time
import uuid
from collections import Counter

from sqlalchemy.orm import Session

from app.core import tracing
from app.core.config import settings
from app.core.db import utcnow
from app.exceptions import engine as exception_engine
from app.models import Approval, Workflow, WorkflowException, WorkflowStep
from app.services import audit as audit_service
from app.workflows import registry
from app.workflows.types import FlowException, StepContext, StepResult, WorkflowDefinition

DONE = {"completed", "resolved", "skipped"}

logger = logging.getLogger(__name__)

# One step executed this many times in one run without the workflow finishing means rewinds are oscillating. Legitimate
# recovery stays far below it: retries are capped per exception (max_retries <= 2) and each vendor rewind excludes a vendor.
MAX_EXECUTIONS_PER_STEP = 25
TRACE_COUNTERS = ("llm_calls", "llm_input_tokens", "llm_output_tokens", "tool_calls")
_clock = time.monotonic  # wall clock for the per-run deadline (tests replace it)


def create_workflow(db: Session, definition: WorkflowDefinition, *, org_id: int, title: str, request=None,
                    created_by: int | None = None, context: dict | None = None, is_demo: bool = False,
                    step_delay: float | None = None) -> Workflow:
    wf = Workflow(
        org_id=org_id, function_key=definition.function_key, definition_key=definition.key,
        request_id=request.id if request else None, created_by=created_by, title=title, status="pending",
        context=audit_service.json_safe(context or {}), is_demo=is_demo, step_delay=step_delay,
    )
    db.add(wf)
    db.flush()
    for i, s in enumerate(definition.steps):
        db.add(WorkflowStep(workflow_id=wf.id, key=s.key, name=s.name, position=i, kind=s.kind, action=s.action))
    db.flush()
    if definition.plan_fn:
        wf.plan = audit_service.json_safe(definition.plan_fn(wf))
    db.commit()
    return wf


def steps_of(db: Session, wf: Workflow) -> list[WorkflowStep]:
    return db.query(WorkflowStep).filter(WorkflowStep.workflow_id == wf.id).order_by(WorkflowStep.position).all()


def next_step(db: Session, wf: Workflow) -> WorkflowStep | None:
    for s in steps_of(db, wf):
        if s.status not in DONE:
            return s
    return None


def rewind(db: Session, wf: Workflow, key: str) -> None:
    steps = steps_of(db, wf)
    pos = next(s.position for s in steps if s.key == key)
    for s in steps:
        if s.position >= pos and s.status != "pending":
            s.status = "pending"
            s.completed_at = None
            s.error = None
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine",
                         action="workflow.rewound", input={"to_step": key}, reason="Re-planning after resolution")
    db.commit()


class _RunState:
    """Bookkeeping for one engine run: when it began, what it executed and how often each step ran."""

    def __init__(self) -> None:
        self.started = _clock()
        self.executed = 0
        self.per_step: Counter[str] = Counter()

    def elapsed_s(self) -> float:
        return _clock() - self.started


def _trace_snapshot() -> dict:
    """The current trace's id and counters (LLM calls and tokens, tool calls), for audit output and the closing event."""
    state = tracing.current()
    return {"trace_id": state.trace_id if state else None,
            "counters": {**dict.fromkeys(TRACE_COUNTERS, 0), **(state.counters if state else {})}}


def _progress(db: Session, wf: Workflow, step: WorkflowStep | None) -> dict:
    steps = steps_of(db, wf)
    return {"steps_completed": sum(s.status in DONE for s in steps), "steps_total": len(steps),
            "current_step": step.key if step else wf.current_step_key}


def run(db: Session, workflow_id: int) -> Workflow | None:
    wf = db.get(Workflow, workflow_id)
    if wf is None or wf.status in ("completed", "cancelled"):
        return wf
    # One trace per engine run: every step, tool call and model call below logs this id and adds to its counters.
    # A resumed run gets a new id; workflow_id on every event ties the runs of one workflow together.
    with tracing.trace_scope(f"wf{wf.id}-{uuid.uuid4().hex[:8]}"):
        rs = _RunState()
        try:
            stop = _drive(db, wf, rs)
        except Exception:
            _run_finished(workflow_id, rs, "crashed", "exception", logging.ERROR)
            raise
        _run_finished(workflow_id, rs, wf.status, stop)
    return wf


def _run_finished(workflow_id: int, rs: _RunState, status: str, reason: str, level: int = logging.INFO) -> None:
    counters = _trace_snapshot()["counters"]
    tracing.event("workflow.run_finished", level, workflow_id=workflow_id, status=status, reason=reason, steps_executed=rs.executed,
                  elapsed_ms=int(rs.elapsed_s() * 1000), **{k: counters[k] for k in TRACE_COUNTERS})


def _drive(db: Session, wf: Workflow, rs: _RunState) -> str:
    """Execute steps until the workflow finishes, pauses or a limit trips. Returns why it stopped."""
    definition = registry.get(wf.definition_key, db)
    resumed = wf.started_at is not None
    if not resumed:
        wf.started_at = utcnow()
    wf.status = "running"
    wf.error = None
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine",
                         action="workflow.resumed" if resumed else "workflow.started",
                         output={"definition": definition.key, "trace_id": tracing.current_trace_id()})
    db.commit()
    delay = wf.step_delay if wf.step_delay is not None else settings.step_delay
    deadline = settings.workflow_deadline_s

    budget = max(200, 40 * len(definition.steps))  # hard cap against runaway rewinds; scales with workflow size
    tracing.event("workflow.run_started", workflow_id=wf.id, definition=definition.key, resumed=resumed,
                  steps_total=len(definition.steps), budget=budget, deadline_s=deadline)
    for used in range(budget):
        db.refresh(wf)
        if wf.status == "cancelled":
            if definition.on_cancel:  # cancelled while a step was running: undo whatever that step still booked
                definition.on_cancel(db, wf)
                db.commit()
            return "cancelled"
        step = next_step(db, wf)
        if step is None:
            _finish(db, wf, definition)
            return "finished"
        wf.current_step_key = step.key
        if step.status in ("waiting_human", "waiting_external"):
            wf.status = step.status
            db.commit()
            return step.status
        if step.status == "failed":
            wf.status = "failed"
            db.commit()
            return "step_failed"
        # Checked between steps only: a handler is never interrupted, so state stays consistent and Retry resumes here.
        elapsed = rs.elapsed_s()
        if used and deadline > 0 and elapsed > deadline:
            p = _progress(db, wf, step)
            _halt(db, wf, "deadline_exceeded", p,
                  f"WORKFLOW_DEADLINE_EXCEEDED: stopped before step '{step.key}' after {elapsed:.0f}s, past the {deadline:g}s "
                  f"limit for one run; {p['steps_completed']} of {p['steps_total']} steps are done. Retry resumes from '{step.key}'.",
                  deadline_s=deadline, elapsed_ms=int(elapsed * 1000), executions=rs.executed)
            return "deadline_exceeded"
        # No-progress breaker: one step run over and over in one run means rewinds are oscillating, not recovering.
        if rs.per_step[step.key] >= MAX_EXECUTIONS_PER_STEP:
            p = _progress(db, wf, step)
            _halt(db, wf, "no_progress", p,
                  f"WORKFLOW_NO_PROGRESS: step '{step.key}' already ran {rs.per_step[step.key]} times in this run without the "
                  f"workflow finishing (likely a rewind loop); {p['steps_completed']} of {p['steps_total']} steps are done.",
                  step_executions=rs.per_step[step.key], limit=MAX_EXECUTIONS_PER_STEP, executions=rs.executed,
                  most_run={k: n for k, n in rs.per_step.most_common(5)})
            return "no_progress"
        rs.per_step[step.key] += 1
        rs.executed += 1
        if _execute(db, wf, definition, step) == "stop":
            return wf.status
        if delay:
            time.sleep(delay)
    p = _progress(db, wf, None)
    _halt(db, wf, "budget_exhausted", p,
          f"Workflow used its whole budget of {budget} step executions without finishing (possible loop); "
          f"it reached step '{p['current_step']}' with {p['steps_completed']} of {p['steps_total']} steps done.",
          budget=budget, executions=rs.executed, most_run={k: n for k, n in rs.per_step.most_common(5)})
    return "budget_exhausted"


def _halt(db: Session, wf: Workflow, reason: str, progress: dict, message: str, **detail) -> None:
    """A limit tripped: fail with a structured reason and the partial progress, keeping every persisted step.

    Steps already finished stay finished and the next one stays pending, so Retry carries on from where this run stopped.
    The workflow is marked failed rather than left running: the recovery sweeper resumes running workflows by itself, which
    would turn a limit into an endless series of runs."""
    wf.status = "failed"
    wf.error = message
    tracing.event(f"workflow.{reason}", logging.WARNING, workflow_id=wf.id, **progress, **detail)
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine",
                         action=f"workflow.{reason}", output={"reason": reason, **progress, **detail, **_trace_snapshot()},
                         result="failed", status="failed", reason=wf.error)
    db.commit()


def _execute(db: Session, wf: Workflow, definition: WorkflowDefinition, step: WorkflowStep) -> str:
    sdef = definition.step(step.key)
    sctx = StepContext(db, wf, step, definition, sdef)
    step.status = "running"
    step.attempts += 1
    step.started_at = step.started_at or utcnow()
    step.error = None
    if sdef.input_fn:
        step.input = audit_service.json_safe(sdef.input_fn(sctx))
    db.commit()
    t0 = time.perf_counter()
    tracing.event("step.started", workflow_id=wf.id, step=step.key, attempt=step.attempts)
    code = None
    try:
        result = sdef.handler(sctx)
    except FlowException as fe:
        db.commit()  # keep context the handler recorded before raising
        code = fe.code
        outcome = _on_exception(sctx, fe)
    except Exception:  # noqa: BLE001 - classified by the exception engine
        db.rollback()
        # The raw message can carry SQL, provider errors or paths, and these fields are shown to tenant users.
        # Show a reference instead and keep the detail in the server log.
        ref = uuid.uuid4().hex[:8]
        logger.error("Unexpected error in step %s of workflow %s (ref %s)", step.key, wf.id, ref, exc_info=True)
        code = "UNEXPECTED_ERROR"
        outcome = _on_exception(sctx, FlowException(code, f"Unexpected internal error (reference {ref}); details are in the server log."))
    else:
        outcome = _apply(sctx, result, int((time.perf_counter() - t0) * 1000))
    tracing.event("step.finished", workflow_id=wf.id, step=step.key, status=step.status, outcome=outcome, attempt=step.attempts,
                  duration_ms=int((time.perf_counter() - t0) * 1000), exception=code)
    return outcome


def _apply(sctx: StepContext, result: StepResult, duration_ms: int) -> str:
    db, step = sctx.db, sctx.step
    if result.ctx_patch:
        sctx.set(**result.ctx_patch)
    step.output = audit_service.json_safe(result.output)
    step.decision = result.decision
    step.reason = result.reason
    if result.status == "wait_human":
        from app.services import approvals as approval_service

        approval_service.open_approval(sctx, result.approval)
        return "stop"
    if result.status == "wait_external":
        return _wait_external(sctx, result)
    recovered = exception_engine.mark_recovered(db, step)
    if result.status == "skipped":
        step.status = "skipped"
    else:
        step.status = "resolved" if recovered else "completed"
    step.completed_at = utcnow()
    sctx.audit(f"step.{step.status}", actor_type="system", actor="FlowForge Engine",
               input={"step": step.key, "attempt": step.attempts, "trace_id": tracing.current_trace_id()}, output=step.output, result="ok",
               reason=result.reason or result.decision, status=step.status, duration_ms=duration_ms)
    db.commit()
    return "continue"


def _wait_external(sctx: StepContext, result: StepResult) -> str:
    """Pause until something outside FlowForge happens (a vendor replies, goods arrive).

    The input may land between the handler looking for it and this pause being saved. Whoever records an input saves it
    first and then wakes a waiting step; this side saves the pause first and then looks for the input again. In either
    order one of the two notices the other, so a workflow is never left waiting for something it already has."""
    db, wf, step = sctx.db, sctx.workflow, sctx.step
    step.status = wf.status = "waiting_external"
    sctx.audit("step.waiting_external", actor_type="system", actor="FlowForge Engine", input={"step": step.key},
               output=step.output, reason=result.reason, status="waiting")
    db.commit()
    if sctx.sdef.ready_fn and sctx.sdef.ready_fn(sctx):
        step.status = "pending"
        wf.status = "running"
        db.commit()
        return "continue"
    return "stop"


def _on_exception(sctx: StepContext, fe: FlowException) -> str:
    db, wf, step = sctx.db, sctx.workflow, sctx.step
    outcome = exception_engine.handle(sctx, fe)
    if outcome.kind == "retry":
        step.status = "pending"
        db.commit()
        return "continue"
    if outcome.kind == "resolved":
        if outcome.patch:
            sctx.set(**outcome.patch)
        step.status = "pending"
        if outcome.rewind_to:
            db.commit()
            rewind(db, wf, outcome.rewind_to)
        db.commit()
        return "continue"
    if outcome.kind == "waiting_human":
        step.status = "waiting_human"
        step.error = fe.message
        wf.status = "waiting_human"
        db.commit()
        return "stop"
    step.status = "failed"
    step.error = fe.message
    wf.status = "failed"
    wf.error = f"{fe.code}: {fe.message}"
    sctx.audit("workflow.failed", reason=wf.error, result="failed", status="failed",
               input={"step": step.key}, output={"exception": fe.code, "trace_id": tracing.current_trace_id()})
    db.commit()
    return "stop"


def _finish(db: Session, wf: Workflow, definition: WorkflowDefinition) -> None:
    unmet = definition.completion_criteria(db, wf)
    if unmet:
        wf.status = "failed"
        wf.error = "Completion criteria not met: " + "; ".join(unmet)
        audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine",
                             action="workflow.failed", output=_trace_snapshot(), result="failed", reason=wf.error, status="failed")
    else:
        wf.status = "completed"
        wf.completed_at = utcnow()
        audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="system", actor="FlowForge Engine",
                             action="workflow.completed", output={"outcome": wf.outcome, **_trace_snapshot()}, result="ok",
                             reason="All steps finished and completion criteria satisfied", status="completed")
    db.commit()


def cancel(db: Session, wf: Workflow, actor: str, reason: str) -> None:
    wf.status = "cancelled"
    wf.completed_at = utcnow()
    wf.error = reason
    for s in steps_of(db, wf):
        if s.status in ("pending", "waiting_human", "waiting_external", "running"):
            s.status = "skipped"
            s.reason = s.reason or f"Workflow cancelled: {reason}"
    for a in db.query(Approval).filter(Approval.workflow_id == wf.id, Approval.status == "pending").all():
        a.status = "rejected"
        a.decision_note = f"Workflow cancelled: {reason}"
        a.decided_at = utcnow()
        a.decided_by = actor
    for e in db.query(WorkflowException).filter(WorkflowException.workflow_id == wf.id,
                                                WorkflowException.status.in_(["awaiting_review", "escalated"])).all():
        e.status = "rejected"
        e.resolved_at = utcnow()
        e.resolved_by = actor
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="user", actor=actor,
                         action="workflow.cancelled", reason=reason, status="cancelled")
    definition = registry.get(wf.definition_key, db)
    if definition.on_cancel:
        definition.on_cancel(db, wf)
    db.commit()


def retry_failed(db: Session, wf: Workflow, actor: str) -> None:
    step = next((s for s in steps_of(db, wf) if s.status == "failed"), None)
    if step is None:
        step = next_step(db, wf)
    if step is not None:
        step.status = "pending"
        step.error = None
        for e in db.query(WorkflowException).filter(WorkflowException.step_id == step.id,
                                                    WorkflowException.status == "failed").all():
            e.status = "retrying"
            e.resolved_by = actor
            e.resolution = f"Retry requested by {actor}"
    wf.status = "running"
    wf.error = None
    audit_service.record(db, org_id=wf.org_id, workflow_id=wf.id, actor_type="user", actor=actor,
                         action="workflow.retry_requested", input={"step": step.key if step else None},
                         reason="Operator retry after failure", status="running")
    db.commit()
