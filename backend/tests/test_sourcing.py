"""Company Sourcing: the workflow that calls crustdata.find_companies. Nothing here touches the network."""
import pytest

from app.core.config import settings
from app.integrations import crustdata
from app.models import AuditEvent, BusinessFunction, Integration, Organization, ToolExecution, Workflow
from app.services import crustdata_leads as leads
from app.services import seed
from app.workflows import sourcing
from tests.helpers import client_for

RUN = "/api/functions/sourcing/run"


class FakeClient:
    def __init__(self, *a, **k):
        self.credits_used = 0.0


@pytest.fixture
def live(monkeypatch):
    calls = []

    def fake_find_leads(client, **kw):
        calls.append(kw)
        client.credits_used += 2.45
        return [leads.Lead(1, "Example Co", "example.com", "San Francisco, CA", "series_a", 12_000_000, "2026-03-01", 21,
                           [leads.Founder("Ada", "CEO", "https://www.linkedin.com/in/ada")])]

    monkeypatch.setattr(settings, "crustdata_api_key", "test-key")
    monkeypatch.setattr(crustdata, "CrustdataClient", FakeClient)
    monkeypatch.setattr(leads, "find_leads", fake_find_leads)
    return calls


def test_a_run_calls_crustdata_and_shows_up_everywhere(db, users, live):
    admin = client_for("admin")
    r = admin.post(RUN, json={"text": sourcing.EXAMPLE})
    assert r.status_code == 201, r.text
    wf = admin.get(f"/api/workflows/{r.json()['id']}").json()
    assert wf["status"] == "completed" and wf["function_key"] == "sourcing"
    assert wf["outcome"] == "1 companies shortlisted (2.45 Crustdata credits)"
    step = next(s for s in wf["steps"] if s["key"] == "find_companies")
    assert step["output"]["companies"][0]["name"] == "Example Co"
    assert live[0]["city"] == "San Francisco" and live[0]["round_type"] == "series_a" and live[0]["want"] == 4
    assert db.query(ToolExecution).filter_by(tool_name=sourcing.TOOL, status="completed").count() == 1
    assert db.query(AuditEvent).filter_by(action=f"tool.{sourcing.TOOL}").count() == 1
    assert db.query(Integration).filter_by(key="people_data").one().calls_total == 1


def test_without_a_key_it_says_so_and_invents_nothing(db, users, monkeypatch):
    monkeypatch.setattr(settings, "crustdata_api_key", "")
    admin = client_for("admin")
    wf = admin.get(f"/api/workflows/{admin.post(RUN, json={'text': sourcing.EXAMPLE}).json()['id']}").json()
    assert wf["status"] == "completed" and "not configured" in wf["outcome"]
    assert next(s for s in wf["steps"] if s["key"] == "find_companies")["output"]["companies"] == []


def test_a_spent_daily_budget_fails_with_the_reason_and_calls_nothing(db, users, live, monkeypatch):
    monkeypatch.setattr(settings, "crustdata_daily_credits", 0.0)
    admin = client_for("admin")
    wf = admin.get(f"/api/workflows/{admin.post(RUN, json={'text': sourcing.EXAMPLE}).json()['id']}").json()
    assert wf["status"] == "failed" and "CREDIT_BUDGET_EXCEEDED" in wf["error"] and live == []


def test_unknown_city_or_wrong_role_creates_nothing(db, users, live):
    before = db.query(Workflow).count()
    r = client_for("admin").post(RUN, json={"text": "AI startups in Berlin"})
    assert r.status_code == 422 and "San Francisco" in r.json()["detail"]
    assert client_for("requester").post(RUN, json={"text": sourcing.EXAMPLE}).status_code == 403
    assert db.query(Workflow).count() == before and live == []


def test_parse_query_reads_the_filters_and_keeps_within_the_credit_ceiling(monkeypatch):
    q = sourcing.parse_query("Find 2 fintech startups in Bangalore with a seed round in the past 6 months")
    assert (q["city"], q["country"], q["round_type"], q["months"], q["want"], q["industry"]) == \
        ("Bengaluru", "IND", "seed", 6, 2, "FinTech")
    assert sourcing.parse_query("find 25 startups in London, Series B")["want"] == 4
    monkeypatch.setattr(settings, "crustdata_max_credits_per_call", 30.0)
    assert sourcing.parse_query("find 25 startups in London")["want"] == 13


def test_an_existing_organisation_gets_the_function_on_start(db, users):
    org = db.query(Organization).first()
    db.query(BusinessFunction).filter_by(key="sourcing").delete()
    db.commit()
    seed.ensure_data_functions(db, org)
    seed.ensure_data_functions(db, org)
    assert db.query(BusinessFunction).filter_by(org_id=org.id, key="sourcing").count() == 1
    body = client_for("admin").get("/api/functions/sourcing").json()
    assert body["definition"]["run_path"] == "/functions/sourcing/run" and len(body["definition"]["steps"]) == 2
