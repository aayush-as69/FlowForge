"""The crustdata.find_companies agent tool: scope boundary, credit budgets, audit trail and idempotent replay."""
import dataclasses
from datetime import timedelta

import pytest

from app.agents.tools import TOOLS, call_tool
from app.core.config import settings
from app.core.db import utcnow
from app.integrations import adapters, crustdata
from app.integrations.adapters import PeopleDataAdapter
from app.models import AuditEvent, ToolExecution
from app.services import crustdata_leads as leads
from app.workflows import engine as wf_engine
from app.workflows import registry
from app.workflows.procurement import AGENT_SCOPES
from app.workflows.types import FlowException, StepContext, StepDef
from tests.helpers import ROUTINE, run_request

TOOL = "crustdata.find_companies"


class FakeClient:
    """Stands in for CrustdataClient: records usage the way the real one does from X-Credits-Used."""
    instances: list = []

    def __init__(self, *a, **k):
        self.credits_used = 0.0
        FakeClient.instances.append(self)


def fake_find_leads(client, **kw):
    client.credits_used += 0.45 + 2 * 2  # one search of 15 results plus two enrichments
    client.kw = kw
    return [leads.Lead(1, "Co1", "co1.ai", "San Francisco, CA", "series_a", 12_000_000, "2026-03-01", 21,
                       [leads.Founder("Ada", "CEO", "https://www.linkedin.com/in/ada")]),
            leads.Lead(2, "Co2", "co2.ai", "San Francisco, CA", "series_a", 9_000_000, "2026-02-01", 14, [])]


@pytest.fixture
def live(monkeypatch):
    FakeClient.instances = []
    monkeypatch.setattr(settings, "crustdata_api_key", "test-key")
    monkeypatch.setattr(crustdata, "CrustdataClient", FakeClient)
    monkeypatch.setattr(leads, "find_leads", fake_find_leads)
    return monkeypatch


def sctx_for(db, users, *, scopes=frozenset({"people_data:read"}), allowed=(TOOL,)):
    wf = run_request(db, users, ROUTINE)
    step = next(s for s in wf_engine.steps_of(db, wf) if s.key == "market_check")
    definition = dataclasses.replace(registry.get("procurement.standard"), agent_scopes=frozenset(scopes))
    sdef = StepDef(key=step.key, name="x", handler=lambda s: None, allowed_tools=tuple(allowed))
    return StepContext(db, wf, step, definition, sdef)


def test_tool_is_registered_scoped_and_not_granted_to_procurement():
    assert TOOLS[TOOL].scope == "people_data:read" and TOOLS[TOOL].integration == "people_data"
    assert adapters.ADAPTER_CLASSES["people_data"] is PeopleDataAdapter
    assert "people_data:read" not in AGENT_SCOPES  # procurement's agent cannot call it unless that is granted explicitly


def test_tool_is_blocked_without_the_scope_or_step_permission(db, users):
    with pytest.raises(FlowException) as e:
        call_tool(sctx_for(db, users, scopes=frozenset()), TOOL, city="San Francisco")
    assert e.value.code == "PERMISSION_BOUNDARY" and "scope" in str(e.value)
    with pytest.raises(FlowException) as e:
        call_tool(sctx_for(db, users, allowed=()), TOOL, city="San Francisco")
    assert "not allowed in step" in str(e.value)


def test_without_a_key_it_returns_an_empty_labelled_result_and_never_invents_data(db, users, monkeypatch):
    monkeypatch.setattr(settings, "crustdata_api_key", "")
    out = call_tool(sctx_for(db, users), TOOL, city="San Francisco")
    assert out["delivery"] == "simulated" and out["companies"] == [] and out["credits_used"] == 0.0


def test_live_call_is_budgeted_audited_and_recorded(db, users, live):
    sctx = sctx_for(db, users)
    out = call_tool(sctx, TOOL, city="San Francisco", want=2, max_credits=50)
    assert out["delivery"] == "crustdata" and out["count"] == 2 and out["credits_used"] == pytest.approx(4.45)
    assert out["companies"][0]["founders"][0]["linkedin_url"] == "https://www.linkedin.com/in/ada"
    assert out["credit_ceiling"] == settings.crustdata_max_credits_per_call  # the caller's 50 is capped at the per-call limit
    assert FakeClient.instances[0].kw["max_credits"] == settings.crustdata_max_credits_per_call
    event = (db.query(AuditEvent).filter(AuditEvent.workflow_id == sctx.workflow.id, AuditEvent.action == f"tool.{TOOL}").one())
    assert event.actor == "PEOPLE_DATA" and event.result == "ok" and event.output["credits_used"] == pytest.approx(4.45)
    assert db.query(ToolExecution).filter_by(tool_name=TOOL, status="completed").count() == 1


def test_identical_call_replays_without_spending_again(db, users, live):
    sctx = sctx_for(db, users)
    first = call_tool(sctx, TOOL, city="San Francisco", want=2)
    again = call_tool(sctx, TOOL, city="San Francisco", want=2)
    assert again == first and len(FakeClient.instances) == 1  # the second call never reached Crustdata
    assert db.query(AuditEvent).filter(AuditEvent.action == "tool.idempotency_replay").count() == 1


def test_daily_budget_stops_the_call_before_any_request(db, users, live):
    live.setattr(settings, "crustdata_daily_credits", 6.0)
    sctx = sctx_for(db, users)
    call_tool(sctx, TOOL, city="San Francisco", want=2)  # spends 4.45 of 6
    second = call_tool(sctx, TOOL, city="Oakland", want=2)  # only 1.55 left: it runs, capped at that ceiling
    assert second["credit_ceiling"] == pytest.approx(1.55)
    with pytest.raises(FlowException) as e:  # 4.45 + 4.45 is over the day's budget, so the next call is refused outright
        call_tool(sctx, TOOL, city="Berkeley", want=2)
    assert e.value.code == "CREDIT_BUDGET_EXCEEDED"
    assert len(FakeClient.instances) == 2  # the refused call never created a client


def test_spend_older_than_24_hours_does_not_count(db, users, live):
    live.setattr(settings, "crustdata_daily_credits", 5.0)
    sctx = sctx_for(db, users)
    call_tool(sctx, TOOL, city="San Francisco", want=2)
    row = db.query(ToolExecution).filter_by(tool_name=TOOL).one()
    row.completed_at = utcnow() - timedelta(hours=25)
    db.commit()
    assert PeopleDataAdapter(db).credits_spent_today(sctx.workflow.org_id) == 0.0
    assert call_tool(sctx, TOOL, city="Oakland", want=2)["delivery"] == "crustdata"


def test_other_organisations_spend_is_not_counted(db, users, live):
    from app.models import Organization

    sctx = sctx_for(db, users)
    call_tool(sctx, TOOL, city="San Francisco", want=2)
    other = Organization(name="Other tenant")
    db.add(other)
    db.flush()
    assert PeopleDataAdapter(db).credits_spent_today(other.id) == 0.0


def test_missing_usage_header_falls_back_to_the_worst_case_estimate(db, users, live):
    live.setattr(leads, "find_leads", lambda client, **kw: [leads.Lead(1, "Co1", None, None, None, None, None, None, [])])
    out = call_tool(sctx_for(db, users), TOOL, city="San Francisco", want=1)  # the client never saw X-Credits-Used
    assert out["credits_estimated"] is True and out["credits_used"] == leads.estimate_credits(15, 1)


def test_bad_arguments_are_rejected_before_any_spend(db, users, live):
    with pytest.raises(FlowException):
        call_tool(sctx_for(db, users), TOOL, city="", round_type="Series A; drop")
    assert FakeClient.instances == []


def test_lead_finder_refuses_a_search_that_alone_could_pass_the_budget():
    class NoCalls:
        credits_used = 0.0

        def __getattr__(self, name):
            raise AssertionError("no request may be made")

    with pytest.raises(crustdata.CreditBudgetExceeded):
        leads.find_leads(NoCalls(), want=10, search_limit=100, max_credits=2.0)
