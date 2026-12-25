"""Per-run limits and tracing in the workflow engine: wall-clock deadline, step budget, no-progress breaker, trace events."""
import json
import logging

import pytest

from app.core import tracing
from app.core.config import settings
from app.exceptions import engine as exc_engine
from app.exceptions.engine import ExceptionSpec, ResolverResult
from app.models import AuditEvent, Workflow
from app.workflows import engine, registry
from app.workflows.types import FlowException, StepDef, StepResult, WorkflowDefinition

from tests.helpers import ROUTINE, play_vendor, run_request

CLOCK = {"t": 1000.0}


def tick(seconds):
    def handler(sctx):
        CLOCK["t"] += seconds
        return StepResult(output={"step": sctx.step.key, "trace_id": sctx.trace_id})
    return handler


def loops_back(sctx):
    raise FlowException("LIMITS_LOOP", "the next step keeps undoing the previous one")


exc_engine.register(ExceptionSpec("LIMITS_LOOP", "system", resolvers=[
    lambda sctx, fe: ResolverResult(True, "starting over", rewind_to="a")]))
exc_engine.REGISTRY["LIMITS_LOOP"].resolvers[0].__name__ = "limits_rewind"


@pytest.fixture()
def fake_clock(monkeypatch):
    CLOCK["t"] = 1000.0
    monkeypatch.setattr(engine, "_clock", lambda: CLOCK["t"])
    return CLOCK


def define(key, *steps):
    return registry.register(WorkflowDefinition(key=key, function_key="toy", name=key, steps=[StepDef(k, k, h) for k, h in steps]))


def make(db, defn):
    return engine.create_workflow(db, defn, org_id=1, title=defn.key, context={})


def statuses(db, wf):
    return {s.key: s.status for s in engine.steps_of(db, wf)}


def audits(db, wf, action):
    return db.query(AuditEvent).filter_by(workflow_id=wf.id, action=action).order_by(AuditEvent.id).all()


def trace_events(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "flowforge.trace"]


def test_deadline_stops_between_steps_with_partial_progress_and_retry_resumes(db, users, fake_clock, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    monkeypatch.setattr(settings, "workflow_deadline_s", 10.0)
    wf = make(db, define("limits_deadline", ("a", tick(4)), ("b", tick(4)), ("c", tick(4)), ("d", tick(4))))
    engine.run(db, wf.id)
    db.refresh(wf)
    # a, b, c ran (12s > 10s); d was never started and is still pending, so nothing is lost
    assert wf.status == "failed" and wf.current_step_key == "d"
    assert statuses(db, wf) == {"a": "completed", "b": "completed", "c": "completed", "d": "pending"}
    assert wf.error.startswith("WORKFLOW_DEADLINE_EXCEEDED") and "3 of 4" in wf.error and "'d'" in wf.error
    hit = audits(db, wf, "workflow.deadline_exceeded")
    assert len(hit) == 1
    out = hit[0].output
    assert out["reason"] == "deadline_exceeded" and out["steps_completed"] == 3 and out["steps_total"] == 4
    assert out["current_step"] == "d" and out["deadline_s"] == 10.0 and out["elapsed_ms"] == 12000 and out["executions"] == 3
    assert out["trace_id"].startswith(f"wf{wf.id}-") and out["counters"]["llm_calls"] == 0
    ev = [e for e in trace_events(caplog) if e["event"] == "workflow.deadline_exceeded"]
    assert ev and ev[0]["steps_completed"] == 3 and ev[0]["current_step"] == "d" and ev[0]["trace_id"] == out["trace_id"]
    finished = [e for e in trace_events(caplog) if e["event"] == "workflow.run_finished"]
    assert finished[-1]["reason"] == "deadline_exceeded" and finished[-1]["status"] == "failed" and finished[-1]["steps_executed"] == 3

    engine.retry_failed(db, wf, "Operator")
    engine.run(db, wf.id)
    db.refresh(wf)
    steps = engine.steps_of(db, wf)
    assert wf.status == "completed" and wf.error is None
    assert [s.attempts for s in steps] == [1, 1, 1, 1]  # only d ran again
    resumed = audits(db, wf, "workflow.resumed")
    assert resumed and resumed[-1].output["trace_id"] != out["trace_id"]  # a new run is a new trace


def test_deadline_always_lets_a_run_execute_one_step(db, users, fake_clock, monkeypatch):
    monkeypatch.setattr(settings, "workflow_deadline_s", 1.0)
    wf = make(db, define("limits_one_step", ("a", tick(5)), ("b", tick(5))))
    engine.run(db, wf.id)
    db.refresh(wf)
    assert statuses(db, wf) == {"a": "completed", "b": "pending"} and wf.status == "failed"
    engine.retry_failed(db, wf, "Operator")
    engine.run(db, wf.id)  # the deadline is per run, so a retry always makes progress
    db.refresh(wf)
    assert wf.status == "completed"


def test_zero_deadline_disables_the_check(db, users, fake_clock, monkeypatch):
    monkeypatch.setattr(settings, "workflow_deadline_s", 0.0)
    wf = make(db, define("limits_no_deadline", ("a", tick(10_000)), ("b", tick(10_000))))
    engine.run(db, wf.id)
    assert db.get(Workflow, wf.id).status == "completed"


def test_rewind_loop_trips_the_no_progress_breaker_before_the_budget(db, users, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    wf = make(db, define("limits_loop", ("a", tick(0)), ("b", loops_back), ("c", tick(0))))
    engine.run(db, wf.id)
    db.refresh(wf)
    assert wf.status == "failed" and wf.error.startswith("WORKFLOW_NO_PROGRESS") and "'a'" in wf.error
    assert not audits(db, wf, "workflow.budget_exhausted")
    out = audits(db, wf, "workflow.no_progress")[0].output
    assert out["current_step"] == "a" and out["step_executions"] == engine.MAX_EXECUTIONS_PER_STEP
    assert out["limit"] == engine.MAX_EXECUTIONS_PER_STEP and out["steps_total"] == 3 and out["steps_completed"] == 0
    assert out["executions"] < max(200, 40 * 3)  # stopped well before the global budget
    assert out["most_run"] == {"a": 25, "b": 25}
    assert any(e["event"] == "workflow.no_progress" and e["step_executions"] == 25 for e in trace_events(caplog))


def test_budget_exhausted_reports_partial_progress(db, users, monkeypatch):
    monkeypatch.setattr(engine, "MAX_EXECUTIONS_PER_STEP", 10_000)  # let the loop run into the global budget instead
    wf = make(db, define("limits_budget", ("a", tick(0)), ("b", loops_back), ("c", tick(0))))
    engine.run(db, wf.id)
    db.refresh(wf)
    assert wf.status == "failed" and "whole budget of 200" in wf.error and "0 of 3" in wf.error
    out = audits(db, wf, "workflow.budget_exhausted")[0].output
    assert out["reason"] == "budget_exhausted" and out["budget"] == 200 and out["executions"] == 200
    assert out["steps_total"] == 3 and out["steps_completed"] == 0 and out["current_step"] in ("a", "b")
    assert out["trace_id"].startswith(f"wf{wf.id}-") and set(engine.TRACE_COUNTERS) <= set(out["counters"])


def test_step_retries_and_human_resolution_do_not_trip_the_breaker(db, users):
    """A step that fails a few times and is retried, then passes, is recovery, not a loop."""
    state = {"n": 0}

    def flaky(sctx):
        state["n"] += 1
        if state["n"] < 3:
            raise FlowException("LIMITS_TRANSIENT", "temporary glitch")
        return StepResult()

    exc_engine.register(ExceptionSpec("LIMITS_TRANSIENT", "system", max_retries=2))
    wf = make(db, define("limits_retry", ("a", tick(0)), ("b", flaky), ("c", tick(0))))
    engine.run(db, wf.id)
    db.refresh(wf)
    assert wf.status == "completed" and not audits(db, wf, "workflow.no_progress")


def test_one_trace_id_per_run_across_step_events(db, users, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    wf = make(db, define("limits_trace", ("a", tick(0)), ("b", tick(0))))
    engine.run(db, wf.id)
    events = trace_events(caplog)
    names = [e["event"] for e in events]
    assert names == ["workflow.run_started", "step.started", "step.finished", "step.started", "step.finished",
                     "workflow.run_finished"]
    ids = {e["trace_id"] for e in events}
    assert len(ids) == 1 and next(iter(ids)).startswith(f"wf{wf.id}-")
    assert all(e["workflow_id"] == wf.id for e in events)
    done = [e for e in events if e["event"] == "step.finished"]
    assert [d["step"] for d in done] == ["a", "b"] and all(d["status"] == "completed" and d["attempt"] == 1 for d in done)
    assert all(isinstance(d["duration_ms"], int) and d["outcome"] == "continue" for d in done)
    end = events[-1]
    assert end["status"] == "completed" and end["reason"] == "finished" and end["steps_executed"] == 2
    assert {"llm_calls", "llm_input_tokens", "llm_output_tokens", "tool_calls", "elapsed_ms"} <= set(end)
    # the id is reachable from the step context, from step audit rows and from the completion audit row
    trace_id = next(iter(ids))
    assert [s.output["trace_id"] for s in engine.steps_of(db, wf)] == [trace_id, trace_id]
    assert all(a.input["trace_id"] == trace_id for a in audits(db, wf, "step.completed"))
    assert audits(db, wf, "workflow.completed")[0].output["trace_id"] == trace_id
    assert tracing.current() is None  # the scope closes with the run


def test_counters_added_during_a_run_land_in_the_closing_event_and_audit(db, users, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")

    def uses_model(sctx):
        tracing.current().add("llm_calls")
        tracing.current().add("llm_input_tokens", 120)
        tracing.current().add("tool_calls", 2)
        return StepResult()

    wf = make(db, define("limits_counters", ("a", uses_model)))
    engine.run(db, wf.id)
    end = [e for e in trace_events(caplog) if e["event"] == "workflow.run_finished"][-1]
    assert end["llm_calls"] == 1 and end["llm_input_tokens"] == 120 and end["tool_calls"] == 2 and end["llm_output_tokens"] == 0
    counters = audits(db, wf, "workflow.completed")[0].output["counters"]
    assert counters["llm_calls"] == 1 and counters["tool_calls"] == 2


def test_unexpected_step_error_is_traced_with_the_exception_code(db, users, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")

    def crash(sctx):
        raise ValueError("boom")

    wf = make(db, define("limits_crash", ("a", crash)))
    engine.run(db, wf.id)
    done = [e for e in trace_events(caplog) if e["event"] == "step.finished"]
    assert done and done[0]["exception"] == "UNEXPECTED_ERROR" and done[0]["status"] == "failed" and done[0]["outcome"] == "stop"
    assert "boom" not in json.dumps(trace_events(caplog))
    assert audits(db, wf, "workflow.failed")[0].output["trace_id"] == done[0]["trace_id"]


def test_routine_procurement_run_is_unaffected(db, users, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    wf = play_vendor(db, run_request(db, users, ROUTINE))
    assert wf.status == "completed", wf.error
    for action in ("workflow.deadline_exceeded", "workflow.no_progress", "workflow.budget_exhausted"):
        assert not audits(db, wf, action)
    events = [e for e in trace_events(caplog) if e.get("workflow_id") == wf.id]
    runs = [e for e in events if e["event"] == "workflow.run_started"]
    assert len(runs) >= 2 and len({e["trace_id"] for e in runs}) == len(runs)  # each run is its own trace
    for start in runs:  # within a run, every step event carries that run's id
        steps = [e for e in events if e["trace_id"] == start["trace_id"] and e["event"].startswith("step.")]
        assert steps and all(e["workflow_id"] == wf.id for e in steps)
