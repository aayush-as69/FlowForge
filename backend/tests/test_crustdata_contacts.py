"""Contact enrichment: the cost is previewed first, nothing is spent without an approval that covers the worst case."""
import pytest

from app.agents.tools import TOOLS, call_tool
from app.core.config import settings
from app.integrations import crustdata as cd
from app.models import AuditEvent
from app.services import crustdata_contacts as cc
from app.workflows.procurement import AGENT_SCOPES
from app.workflows.types import FlowException
from tests.test_crustdata_tool import FakeClient, sctx_for

URLS = ["https://www.linkedin.com/in/ada", "https://www.linkedin.com/in/bob", "https://www.linkedin.com/in/cy"]
PREVIEW, ENRICH = "crustdata.preview_contact_cost", "crustdata.enrich_contacts"
SCOPES = frozenset({"people_data:read", "people_data:contacts"})


class ContactClient(FakeClient):
    """Behaves like the real client: records usage from the API's X-Credits-Used (1 per matched business email)."""
    calls: list = []

    def person_contact_enrich(self, **kw):
        ContactClient.calls.append(kw)
        self.credits_used += 2.0
        return [{"matched_on": URLS[0], "match_status": "matched",
                 "matches": [{"person_data": {"contact": {"business_emails": [{"email": "ada@co1.ai", "status": "deliverable"}]}}}]},
                {"matched_on": URLS[1], "match_status": "matched",
                 "matches": [{"person_data": {"contact": {"business_emails": [{"email": "bob@co2.ai", "status": "catch_all"}]}}}]},
                {"matched_on": URLS[2], "matches": []}]


@pytest.fixture
def live(monkeypatch):
    ContactClient.calls, ContactClient.instances = [], []
    monkeypatch.setattr(settings, "crustdata_api_key", "k")
    monkeypatch.setattr(cd, "CrustdataClient", ContactClient)
    return monkeypatch


def test_prices_follow_the_published_per_type_costs():
    assert cc.per_person(["business_emails"], False) == 1.0
    assert cc.per_person(["business_emails"], True) == 1.5
    assert cc.per_person(["business_emails", "personal_emails", "phone_numbers"], True) == 5.5
    assert cc.per_person(["phone_numbers"], True) == 2.0  # the verified add-on only applies to business emails


def test_preview_is_a_ceiling_and_cleans_the_input():
    p = cc.preview(URLS + [URLS[0], "not a url", ""], ["business_emails"], verified=True)
    assert (p.people, p.per_person_max, p.worst_case, p.best_case, p.spends_credits) == (3, 1.5, 4.5, 0.0, False)
    assert len(p.skipped) == 3
    assert cc.preview([f"https://x.test/{i}" for i in range(40)]).people == cc.MAX_PEOPLE
    with pytest.raises(ValueError):
        cc.preview(URLS, ["ssn"])


def test_enrich_refuses_an_approval_below_the_worst_case_before_any_request():
    class NoCalls:
        credits_used = 0.0

        def person_contact_enrich(self, **kw):
            raise AssertionError("no request may be made")

    for approved in (None, 2.9):
        with pytest.raises(cd.CreditBudgetExceeded):
            cc.enrich(NoCalls(), URLS, approved_credits=approved)


def test_enrich_requests_only_the_chosen_fields_and_reports_matches():
    client = ContactClient()
    ContactClient.calls = []
    out = cc.enrich(client, URLS, approved_credits=3, types=["business_emails"])
    assert ContactClient.calls[0]["fields"] == ["contact.business_emails"] and ContactClient.calls[0]["verified"] is False
    assert out["matched"] == 2 and out["credits_used"] == 2.0 and out["credits_estimated"] is False
    assert [c["match_status"] for c in out["contacts"]] == ["matched", "matched", "not_found"]  # an unmatched person stays empty


def test_tools_are_scoped_and_not_granted_to_procurement():
    assert TOOLS[PREVIEW].scope == "people_data:read" and TOOLS[ENRICH].scope == "people_data:contacts"
    assert not {"people_data:read", "people_data:contacts"} & AGENT_SCOPES


def test_enriching_needs_its_own_scope_even_with_read_access(db, users):
    sctx = sctx_for(db, users, scopes=frozenset({"people_data:read"}), allowed=(PREVIEW, ENRICH))
    assert call_tool(sctx, PREVIEW, profile_urls=URLS)["worst_case"] == 3.0
    with pytest.raises(FlowException) as e:
        call_tool(sctx, ENRICH, profile_urls=URLS, approved_credits=10)
    assert e.value.code == "PERMISSION_BOUNDARY"


def test_preview_tool_works_without_a_key_calls_nothing_and_is_audited(db, users, monkeypatch):
    monkeypatch.setattr(settings, "crustdata_api_key", "")
    sctx = sctx_for(db, users, scopes=SCOPES, allowed=(PREVIEW, ENRICH))
    out = call_tool(sctx, PREVIEW, profile_urls=URLS, verified=True)
    assert out["worst_case"] == 4.5 and out["credits_used"] == 0.0 and out["within_daily_budget"] is True
    assert db.query(AuditEvent).filter(AuditEvent.workflow_id == sctx.workflow.id, AuditEvent.action == f"tool.{PREVIEW}").count() == 1
    sim = call_tool(sctx, ENRICH, profile_urls=URLS, approved_credits=10)
    assert sim["delivery"] == "simulated" and sim["contacts"] == [] and sim["credits_used"] == 0.0


def test_enrich_tool_without_enough_approval_fails_and_spends_nothing(db, users, live):
    sctx = sctx_for(db, users, scopes=SCOPES, allowed=(PREVIEW, ENRICH))
    with pytest.raises(FlowException) as e:
        call_tool(sctx, ENRICH, profile_urls=URLS, approved_credits=1)
    assert e.value.code == "CREDIT_BUDGET_EXCEEDED" and ContactClient.calls == []


def test_approved_enrichment_is_audited_replayed_and_counts_toward_the_daily_budget(db, users, live):
    live.setattr(settings, "crustdata_daily_credits", 4.0)
    sctx = sctx_for(db, users, scopes=SCOPES, allowed=(PREVIEW, ENRICH))
    out = call_tool(sctx, ENRICH, profile_urls=URLS, approved_credits=3)
    assert out["delivery"] == "crustdata" and out["credits_used"] == 2.0 and out["contacts"][0]["business_emails"][0]["email"] == "ada@co1.ai"
    event = db.query(AuditEvent).filter(AuditEvent.workflow_id == sctx.workflow.id, AuditEvent.action == f"tool.{ENRICH}").one()
    assert event.result == "ok" and event.output["credits_used"] == 2.0
    assert call_tool(sctx, ENRICH, profile_urls=URLS, approved_credits=3) == out and len(ContactClient.calls) == 1  # replay: no second spend
    # 2 of the 4 daily credits are gone, so a 3-credit worst case is refused even though it was approved
    assert call_tool(sctx, PREVIEW, profile_urls=URLS)["within_daily_budget"] is False
    with pytest.raises(FlowException) as e:
        call_tool(sctx, ENRICH, profile_urls=URLS[:3], approved_credits=5, verified=True)
    assert e.value.code == "CREDIT_BUDGET_EXCEEDED" and len(ContactClient.calls) == 1
