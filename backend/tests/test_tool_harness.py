"""The tool harness in call_tool: kill switch, repeated-call breaker, in-call retries, unknown outcomes, audit truncation, traces."""
from __future__ import annotations

import dataclasses
import json
import logging

import pytest

from app.agents import tools
from app.agents.tools import TOOLS, call_tool
from app.core import tracing
from app.core.config import settings
from app.exceptions import engine as exception_engine
from app.integrations.adapters import EmailAdapter
from app.integrations.errors import IntegrationRateLimited, IntegrationServerError, IntegrationTimeout
from app.models import AuditEvent, ToolExecution, Vendor
from app.workflows import engine as wf_engine
from app.workflows import registry
from app.workflows.types import FlowException, StepContext, StepDef
from tests.helpers import ROUTINE, run_request

ALL_SCOPES = frozenset(t.scope for t in TOOLS.values())


@pytest.fixture
def sleeps(monkeypatch):
    waited: list[float] = []
    monkeypatch.setattr(tools, "_sleep", waited.append)
    monkeypatch.setattr(settings, "retry_backoff", 0.0)
    monkeypatch.setattr(settings, "tool_retry_attempts", 3)
    monkeypatch.setattr(settings, "tool_max_identical_calls", 3)
    monkeypatch.setattr(settings, "disabled_tools", frozenset())
    return waited


_REAL_TOOLS = dict(TOOLS)


def make_sctx(db, users, wf=None):
    if wf is None:  # run the routine request with the real tools, even when a test has already stubbed one
        stubbed = dict(TOOLS)
        TOOLS.update(_REAL_TOOLS)
        try:
            wf = run_request(db, users, ROUTINE)
        finally:
            TOOLS.update(stubbed)
    step = wf_engine.steps_of(db, wf)[0]
    definition = dataclasses.replace(registry.get("procurement.standard"), agent_scopes=ALL_SCOPES)
    sdef = StepDef(key=step.key, name="harness test", handler=lambda s: None, allowed_tools=tuple(TOOLS))
    return StepContext(db, wf, step, definition, sdef)


def stub(monkeypatch, name, handler):
    monkeypatch.setitem(TOOLS, name, dataclasses.replace(TOOLS[name], handler=handler))


def executions(db, sctx, name):
    return db.query(ToolExecution).filter_by(workflow_id=sctx.workflow.id, step_id=sctx.step.id, tool_name=name).all()


def audits(db, sctx, action):
    rows = db.query(AuditEvent).filter(AuditEvent.workflow_id == sctx.workflow.id, AuditEvent.action == action)
    return rows.order_by(AuditEvent.id).all()


# ------------------------------------------------------------------ registry
def test_every_tool_declares_honest_harness_limits():
    for t in TOOLS.values():
        assert t.timeout_s > 0 and t.max_output_chars > 0, t.name
    assert TOOLS["erp.create_purchase_order"].idempotent is True and TOOLS["vendors.search"].idempotent is True
    for name in ("crustdata.find_companies", "crustdata.enrich_contacts", "crustdata.rank_by_hiring", "accounting.release_payment"):
        assert TOOLS[name].idempotent is False, name
    assert TOOLS["market.vendor_signals"].timeout_s == 45 and TOOLS["crustdata.enrich_contacts"].timeout_s == 60
    for code in ("TOOL_DISABLED", "TOOL_LOOP_DETECTED", "TOOL_OUTCOME_UNKNOWN"):
        spec = exception_engine.spec_for(code)
        assert spec.code == code and spec.max_retries == 0 and spec.human_review and spec.recoverable


def test_email_is_idempotent_only_when_the_transport_deduplicates(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    assert TOOLS["email.send"].is_idempotent(EmailAdapter()) is True  # simulated: nothing is sent
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    assert TOOLS["email.send"].is_idempotent(EmailAdapter()) is False  # SMTP has no idempotency key
    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    assert TOOLS["email.send"].is_idempotent(EmailAdapter()) is True  # Resend deduplicates on Idempotency-Key


# ------------------------------------------------------------------ breaker
def test_breaker_trips_after_the_allowed_identical_executions(db, users, sleeps):
    sctx = make_sctx(db, users)
    vendor = db.query(Vendor).first()
    before = len(audits(db, sctx, "tool.vendors.confirm_availability"))
    for _ in range(3):  # replay=False: each call really asks again
        assert call_tool(sctx, "vendors.confirm_availability", vendor_id=vendor.id)["vendor_id"] == vendor.id
    with pytest.raises(FlowException) as e:
        call_tool(sctx, "vendors.confirm_availability", vendor_id=vendor.id)
    assert e.value.code == "TOOL_LOOP_DETECTED" and e.value.details["executions"] == 3 and e.value.details["limit"] == 3
    assert audits(db, sctx, "tool.loop_detected")[-1].result == "blocked"
    assert len(audits(db, sctx, "tool.vendors.confirm_availability")) - before == 3  # the blocked call never reached the system
    # other arguments are another call
    other = db.query(Vendor).filter(Vendor.id != vendor.id).first()
    assert call_tool(sctx, "vendors.confirm_availability", vendor_id=other.id)["vendor_id"] == other.id


def test_breaker_counts_across_step_executions_within_one_trace(db, users, sleeps):
    wf = run_request(db, users, ROUTINE)
    vendor = db.query(Vendor).first()
    with tracing.trace_scope("tr_harness") as state:
        for _ in range(3):
            call_tool(make_sctx(db, users, wf), "vendors.confirm_availability", vendor_id=vendor.id)
        with pytest.raises(FlowException) as e:
            call_tool(make_sctx(db, users, wf), "vendors.confirm_availability", vendor_id=vendor.id)
        assert e.value.code == "TOOL_LOOP_DETECTED"
        assert state.get("tool_calls") == 3
    # a new run is a new trace: the step may run the call again after a person looked at it
    with tracing.trace_scope("tr_next_run"):
        call_tool(make_sctx(db, users, wf), "vendors.confirm_availability", vendor_id=vendor.id)


def test_replays_do_not_count_towards_the_breaker(db, users, sleeps):
    sctx = make_sctx(db, users)
    before = len(audits(db, sctx, "tool.idempotency_replay"))
    first = call_tool(sctx, "vendors.search", category="harness-category")
    for _ in range(6):
        assert call_tool(sctx, "vendors.search", category="harness-category") == first
    assert len(executions(db, sctx, "vendors.search")) == 1
    assert len(audits(db, sctx, "tool.idempotency_replay")) - before == 6


def test_step_timeout_retries_do_not_trip_the_breaker(db, users, sleeps, monkeypatch):
    """INTEGRATION_TIMEOUT allows 2 step retries: 3 executions of the same call, within the default limit."""
    calls = []

    def slow(sctx, adapter, idempotency_key=None, **args):
        calls.append(1)
        if len(calls) < 3:
            raise IntegrationTimeout("ERP did not respond within 5s")
        return {"erp_ref": "ERP-1"}

    stub(monkeypatch, "erp.create_purchase_order", slow)
    sctx = make_sctx(db, users)
    for _ in range(2):
        with pytest.raises(FlowException) as e:
            call_tool(sctx, "erp.create_purchase_order", po={"po_number": "PO-H"})
        assert e.value.code == "INTEGRATION_TIMEOUT"
    assert call_tool(sctx, "erp.create_purchase_order", po={"po_number": "PO-H"}) == {"erp_ref": "ERP-1"}
    assert len(calls) == 3 and sleeps == []


# ------------------------------------------------------------------ retries
def test_idempotent_tool_is_retried_on_a_transient_error_then_succeeds(db, users, sleeps, monkeypatch):
    calls = []

    def flaky(sctx, adapter, idempotency_key=None, **args):
        calls.append(idempotency_key)
        if len(calls) == 1:
            raise IntegrationServerError("vendor DB failed with HTTP 503")
        if len(calls) == 2:
            raise IntegrationRateLimited("slow down", retry_after=0.25)
        return [{"id": 1, "name": "Acme"}]

    stub(monkeypatch, "vendors.search", flaky)
    sctx = make_sctx(db, users)
    with tracing.trace_scope("tr_retry") as state:
        assert call_tool(sctx, "vendors.search", category="laptop") == [{"id": 1, "name": "Acme"}]
    assert len(calls) == 3 and len(set(calls)) == 1  # one idempotency key for every attempt
    assert sleeps[0] == 0.0 and sleeps[1] == 0.25  # full jitter on base 0, then the provider's Retry-After
    assert state.get("tool_calls") == 3 and state.get("tool_retries") == 2
    rows = executions(db, sctx, "vendors.search")
    assert len(rows) == 1 and rows[0].status == "completed"


def test_exhausted_in_call_retries_are_not_retried_again_by_the_step_engine(db, users, sleeps, monkeypatch):
    calls = []

    def down(sctx, adapter, idempotency_key=None, **args):
        calls.append(1)
        raise IntegrationServerError("vendor DB failed with HTTP 502")

    stub(monkeypatch, "vendors.search", down)
    sctx = make_sctx(db, users)
    with pytest.raises(FlowException) as e:
        call_tool(sctx, "vendors.search", category="laptop")
    assert len(calls) == 3 and e.value.code == "INTEGRATION_UNAVAILABLE"
    assert e.value.details["attempts"] == 3 and e.value.details["auto_retry"] is False
    outcome = exception_engine.handle(sctx, e.value)
    assert outcome.kind == "waiting_human"  # INTEGRATION_UNAVAILABLE would otherwise retry the step once more


def test_a_long_retry_after_is_not_slept_on_the_runner_thread(db, users, sleeps, monkeypatch):
    def limited(sctx, adapter, idempotency_key=None, **args):
        raise IntegrationRateLimited("slow down", retry_after=120)

    stub(monkeypatch, "vendors.search", limited)
    with pytest.raises(FlowException) as e:
        call_tool(make_sctx(db, users), "vendors.search", category="laptop")
    assert sleeps == [] and e.value.details["retry_after_s"] == 120 and e.value.details["auto_retry"] is False


def test_idempotent_timeout_is_explicit_and_left_to_the_step_engine(db, users, sleeps, monkeypatch):
    calls = []

    def slow(sctx, adapter, idempotency_key=None, **args):
        calls.append(1)
        raise IntegrationTimeout("ERP did not respond within 5s")

    stub(monkeypatch, "erp.create_purchase_order", slow)
    with pytest.raises(FlowException) as e:
        call_tool(make_sctx(db, users), "erp.create_purchase_order", po={"po_number": "PO-T"})
    assert len(calls) == 1 and e.value.code == "INTEGRATION_TIMEOUT"
    assert "erp.create_purchase_order" in e.value.message and "10s" in e.value.message
    assert "auto_retry" not in e.value.details  # the exception engine's INTEGRATION_TIMEOUT retries still apply


@pytest.mark.parametrize("error", [IntegrationTimeout("no answer in 60s"), IntegrationServerError("HTTP 500")])
def test_non_idempotent_tool_is_never_retried_and_its_outcome_is_unknown(db, users, sleeps, monkeypatch, error):
    calls = []

    def spend(sctx, adapter, idempotency_key=None, **args):
        calls.append(1)
        raise error

    stub(monkeypatch, "crustdata.enrich_contacts", spend)
    sctx = make_sctx(db, users)
    with pytest.raises(FlowException) as e:
        call_tool(sctx, "crustdata.enrich_contacts", profile_urls=["https://www.linkedin.com/in/ada"])
    assert len(calls) == 1 and sleeps == []
    assert e.value.code == "TOOL_OUTCOME_UNKNOWN" and e.value.details["outcome_unknown"] is True
    assert "reconcile" in e.value.message and "crustdata.enrich_contacts" in e.value.message
    assert executions(db, sctx, "crustdata.enrich_contacts")[0].status == "unknown"


def test_non_idempotent_rate_limit_is_not_retried_but_its_outcome_is_known(db, users, sleeps, monkeypatch):
    calls = []

    def limited(sctx, adapter, idempotency_key=None, **args):
        calls.append(1)
        raise IntegrationRateLimited("rate limit reached", retry_after=1)

    stub(monkeypatch, "crustdata.enrich_contacts", limited)
    with pytest.raises(FlowException) as e:
        call_tool(make_sctx(db, users), "crustdata.enrich_contacts", profile_urls=["https://www.linkedin.com/in/ada"])
    assert len(calls) == 1 and sleeps == [] and e.value.code == "INTEGRATION_UNAVAILABLE"
    assert "outcome_unknown" not in e.value.details


# ------------------------------------------------------------------ kill switch
def test_disabled_tool_is_blocked_before_it_runs_or_replays(db, users, sleeps, monkeypatch):
    sctx = make_sctx(db, users)
    call_tool(sctx, "vendors.search", category="harness-category")
    calls = []
    stub(monkeypatch, "vendors.search", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(settings, "disabled_tools", frozenset({"vendors.search"}))
    for category in ("harness-category", "laptop"):  # a stored result is not served either
        with pytest.raises(FlowException) as e:
            call_tool(sctx, "vendors.search", category=category)
        assert e.value.code == "TOOL_DISABLED" and "FF_DISABLED_TOOLS" in e.value.message and e.value.recoverable is None
    assert calls == []
    blocked = audits(db, sctx, "tool.blocked")[-1]
    assert blocked.result == "blocked" and "disabled" in blocked.reason
    outcome = exception_engine.handle(sctx, e.value)
    assert outcome.kind == "waiting_human"  # an administrator re-enables it, then approves the retry


# ------------------------------------------------------------------ audit truncation and traces
def test_large_output_is_truncated_in_the_audit_but_kept_whole_in_the_execution(db, users, sleeps, monkeypatch):
    big = {"delivery": "simulated", "count": 400, "rows": [{"id": i, "name": f"vendor {i}"} for i in range(400)]}
    stub(monkeypatch, "vendors.search", lambda *a, **k: big)
    monkeypatch.setattr(settings, "tool_audit_output_chars", 500)
    sctx = make_sctx(db, users)
    assert call_tool(sctx, "vendors.search", category="laptop") == big
    out = audits(db, sctx, "tool.vendors.search")[-1].output
    assert out["delivery"] == "simulated" and out["count"] == 400 and "rows" not in out  # short fields stay, the bulk is cut
    marker = out["_truncated"]
    assert marker["cap"] == 500 and marker["chars"] == len(json.dumps(big, ensure_ascii=False, sort_keys=True))
    assert "[truncated" in marker["preview"] and len(marker["preview"]) < 600
    assert executions(db, sctx, "vendors.search")[0].output == big
    call_tool(sctx, "vendors.search", category="laptop")  # the replay's audit copy is bounded too
    assert "_truncated" in audits(db, sctx, "tool.idempotency_replay")[-1].output


def test_small_output_is_audited_unchanged(db, users, sleeps, monkeypatch):
    stub(monkeypatch, "vendors.search", lambda *a, **k: {"rows": [1, 2]})
    sctx = make_sctx(db, users)
    call_tool(sctx, "vendors.search", category="laptop")
    assert audits(db, sctx, "tool.vendors.search")[-1].output == {"rows": [1, 2]}


def test_every_call_emits_a_tool_call_trace_event(db, users, sleeps, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    sctx = make_sctx(db, users)
    with tracing.trace_scope("tr_events"):
        call_tool(sctx, "vendors.search", category="harness-category")
        call_tool(sctx, "vendors.search", category="harness-category")
        with pytest.raises(FlowException):
            call_tool(sctx, "accounting.release_payment", po_number="PO-1")  # destructive without authorisation
    events = [json.loads(r.getMessage()) for r in caplog.records if r.name == "flowforge.trace"]
    calls = [e for e in events if e["event"] == "tool.call" and e["trace_id"] == "tr_events"]  # not the workflow run's own calls
    assert [c["status"] for c in calls] == ["ok", "replayed", "blocked"]
    ok = calls[0]
    assert ok["tool"] == "vendors.search" and ok["attempt"] == 1 and isinstance(ok["latency_ms"], int) and len(ok["idempotency_key"]) == 12


def test_a_call_past_its_budget_is_logged_as_slow(db, users, sleeps, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="flowforge.trace")
    monkeypatch.setitem(TOOLS, "vendors.search", dataclasses.replace(TOOLS["vendors.search"], timeout_s=0.0, handler=lambda *a, **k: []))
    call_tool(make_sctx(db, users), "vendors.search", category="laptop")
    slow = [json.loads(r.getMessage()) for r in caplog.records if r.name == "flowforge.trace" and '"tool.slow"' in r.getMessage()]
    assert slow and slow[0]["tool"] == "vendors.search" and slow[0]["timeout_s"] == 0.0
