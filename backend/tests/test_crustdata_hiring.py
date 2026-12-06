"""Hiring-activity ranking from /job/search: count-only requests, two windows, budgets and the agent tool."""
import json
from datetime import date

import httpx
import pytest

from app.agents.tools import TOOLS, call_tool
from app.core.config import settings
from app.integrations import crustdata as cd
from app.models import AuditEvent
from app.services import crustdata_hiring as hh
from app.workflows.procurement import AGENT_SCOPES
from tests.test_crustdata import client_with
from tests.test_crustdata_tool import FakeClient, sctx_for

TODAY = date(2026, 12, 6)
NAMES = {1: "Alpha", 2: "Beta", 3: "Gamma", 4: "Delta"}
TOOL = "crustdata.rank_by_hiring"


def buckets(**by_id):
    return {"job_listings": [], "next_cursor": None, "total_count": sum(by_id.values()),
            "aggregations": [{"type": "group_by", "field": hh.COMPANY_ID,
                              "buckets": [{"key": int(k[1:]), "count": v, "metadata": {}} for k, v in by_id.items()]}]}


def test_request_is_count_only_with_a_closed_date_window():
    body = hh.count_request([1, 2], date(2026, 11, 6), date(2026, 12, 7), "Engineering")
    assert body["limit"] == 0 and body["aggregations"] == [{"type": "group_by", "field": hh.COMPANY_ID, "size": 2}]
    assert body["filters"]["conditions"] == [
        {"field": hh.COMPANY_ID, "type": "in", "value": [1, 2]},
        {"field": hh.DATE_ADDED, "type": "=>", "value": "2026-11-06"},
        {"field": hh.DATE_ADDED, "type": "<", "value": "2026-12-07"},
        {"field": "job_details.category", "type": "=", "value": "Engineering"}]


def test_clean_ids_drops_junk_and_duplicates():
    assert hh.clean_ids([1, "2", 2, 0, -5, True, None, "x", 3.5]) == [1, 2]


def test_ranks_by_latest_window_then_momentum_and_labels_trend():
    replies = [buckets(c1=9, c2=9, c3=2), buckets(c1=3, c2=12, c3=2, c4=5)]  # latest window, then the one before it
    sent = []

    def handler(req: httpx.Request):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json=replies.pop(0), headers={"X-Credits-Used": "0"})

    client, _ = client_with(handler)
    out = hh.rank_by_hiring(client, NAMES, days=30, today=TODAY)
    got = [(r["name"], r["recent"], r["prior"], r["trend"]) for r in out["ranking"]]
    assert got == [("Alpha", 9, 3, "up"), ("Beta", 9, 12, "down"), ("Gamma", 2, 2, "flat"), ("Delta", 0, 5, "down")]
    assert out["recent_window"] == ["2026-11-07", "2026-12-07"] and out["prior_window"] == ["2026-10-08", "2026-11-07"]
    assert len(sent) == 2 and all(b["limit"] == 0 for b in sent) and out["credits_used"] == 0.0


def test_company_without_postings_is_none_and_new_is_flagged():
    assert hh.trend_of(0, 0) == "none" and hh.trend_of(4, 0) == "new"


def test_more_than_500_companies_are_split_across_requests():
    calls = []

    class C:
        credits_used = 0.0

        def job_search(self, **kw):
            calls.append(kw)
            return {"aggregations": []}

    hh.counts(C(), list(range(1, 1202)), date(2026, 1, 1), date(2026, 2, 1))
    assert [len(c["filters"]["conditions"][0]["value"]) for c in calls] == [500, 500, 201]


def test_stops_when_counting_costs_more_than_the_ceiling():
    class Costly:
        credits_used = 0.0

        def job_search(self, **kw):
            self.credits_used += 1.0
            return {"aggregations": []}

    with pytest.raises(cd.CreditBudgetExceeded):
        hh.rank_by_hiring(Costly(), NAMES, max_credits=0.5, today=TODAY)


def test_needs_at_least_one_valid_company():
    with pytest.raises(cd.IntegrationError):
        hh.rank_by_hiring(object(), {}, today=TODAY)


def test_tool_is_scoped_and_not_granted_to_procurement():
    assert TOOLS[TOOL].scope == "people_data:read" and "people_data:read" not in AGENT_SCOPES


def test_tool_without_a_key_returns_an_empty_labelled_result(db, users, monkeypatch):
    monkeypatch.setattr(settings, "crustdata_api_key", "")
    out = call_tool(sctx_for(db, users, allowed=(TOOL,)), TOOL, companies=[{"company_id": 1, "name": "Alpha"}])
    assert out["delivery"] == "simulated" and out["ranking"] == [] and out["credits_used"] == 0.0


def test_tool_live_is_audited_and_replays(db, users, monkeypatch):
    class HiringClient(FakeClient):
        calls = 0

        def job_search(self, **kw):
            HiringClient.calls += 1
            return buckets(c1=4) if HiringClient.calls % 2 else buckets(c1=1)

    HiringClient.calls = 0
    monkeypatch.setattr(settings, "crustdata_api_key", "k")
    monkeypatch.setattr(cd, "CrustdataClient", HiringClient)
    sctx = sctx_for(db, users, allowed=(TOOL,))
    out = call_tool(sctx, TOOL, companies=[{"company_id": 1, "name": "Alpha"}, {"company_id": "bad"}], days=30)
    assert out["delivery"] == "crustdata" and out["ranking"][0]["recent"] == 4 and out["ranking"][0]["trend"] == "up"
    assert call_tool(sctx, TOOL, companies=[{"company_id": 1, "name": "Alpha"}, {"company_id": "bad"}], days=30) == out
    assert HiringClient.calls == 2  # the replay made no requests
    event = db.query(AuditEvent).filter(AuditEvent.workflow_id == sctx.workflow.id, AuditEvent.action == f"tool.{TOOL}").one()
    assert event.result == "ok" and "credits_used" in event.output


def test_tool_rejects_bad_input_before_any_request(db, users, monkeypatch):
    from app.workflows.types import FlowException

    monkeypatch.setattr(settings, "crustdata_api_key", "k")
    monkeypatch.setattr(cd, "CrustdataClient", lambda: pytest.fail("no client may be built"))
    sctx = sctx_for(db, users, allowed=(TOOL,))
    with pytest.raises(FlowException):
        call_tool(sctx, TOOL, companies=[{"company_id": "x"}])
    with pytest.raises(FlowException):
        call_tool(sctx, TOOL, companies=[{"company_id": 1}], category="")
