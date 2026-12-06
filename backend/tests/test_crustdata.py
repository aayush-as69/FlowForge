"""Crustdata client and the SF Series A task, against a mocked transport (no network, no credits)."""
import json
from datetime import date

import httpx
import pytest

from app.integrations import crustdata as cd
from app.integrations.errors import IntegrationError, IntegrationUnavailable
from app.services import crustdata_leads as leads


def client_with(handler, **kw) -> tuple[cd.CrustdataClient, list[float]]:
    sleeps: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return cd.CrustdataClient(api_key="test-key", base_url="https://api.test", http=http, sleep=sleeps.append, **kw), sleeps


def test_requires_a_key(monkeypatch):
    monkeypatch.setattr(cd.settings, "crustdata_api_key", "")
    with pytest.raises(IntegrationUnavailable):
        cd.CrustdataClient()


def test_sends_auth_version_and_json_and_sums_credits():
    seen = {}

    def handler(req: httpx.Request):
        seen.update(headers=req.headers, body=json.loads(req.content), url=str(req.url))
        return httpx.Response(200, json={"companies": [], "next_cursor": None}, headers={"X-Credits-Used": "0.06"})

    c, _ = client_with(handler)
    c.company_search(filters=cd.cond("locations.country", "in", ["USA"]), limit=2)
    c.company_search(filters=cd.cond("locations.country", "in", ["USA"]), limit=2)
    assert seen["url"] == "https://api.test/company/search"
    assert seen["headers"]["authorization"] == "Bearer test-key" and seen["headers"]["x-api-version"] == "2025-11-01"
    assert seen["body"] == {"limit": 2, "filters": {"field": "locations.country", "type": "in", "value": ["USA"]}}
    assert c.credits_used == pytest.approx(0.12)


def test_retries_429_using_retry_after_then_succeeds():
    replies = [httpx.Response(429, headers={"Retry-After": "3"}, json={"error": {"type": "rate_limit_error", "message": "slow"}}),
               httpx.Response(200, json={"suggestions": [{"value": "Artificial Intelligence"}]})]
    c, sleeps = client_with(lambda req: replies.pop(0))
    assert c.company_autocomplete("taxonomy.categories", "artificial") == ["Artificial Intelligence"]
    assert sleeps == [3.0]


def test_retries_5xx_with_backoff_then_gives_up():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503, json={"error": "down"})

    c, sleeps = client_with(handler, max_retries=2)
    with pytest.raises(IntegrationUnavailable):
        c.company_search(filters=cd.cond("a", "=", 1))
    assert len(calls) == 3 and len(sleeps) == 2 and all(s > 0 for s in sleeps)


def test_does_not_retry_client_errors_and_maps_them():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(400, json={"error": "Invalid Request", "description": "Exactly one identifier must be provided."})

    c, sleeps = client_with(handler)
    with pytest.raises(IntegrationError, match="Exactly one identifier"):
        c.company_search(filters=cd.cond("a", "=", 1))
    assert len(calls) == 1 and sleeps == []
    for status, expect in ((401, "rejected the API key"), (402, "out of credits"), (403, "no access")):
        c, _ = client_with(lambda req, s=status: httpx.Response(s, json={"error": "x"}))
        with pytest.raises(IntegrationUnavailable, match=expect):
            c.company_search(filters=cd.cond("a", "=", 1))


def test_argument_checks_happen_before_any_request():
    c, _ = client_with(lambda req: pytest.fail("no request expected"))
    with pytest.raises(ValueError):
        c.company_search()
    with pytest.raises(ValueError):
        c.company_enrich(domains=["a.com"], names=["A"])
    with pytest.raises(ValueError):
        c.person_enrich(["u"] * 26)
    with pytest.raises(ValueError):
        c.person_contact_enrich(profile_urls=["u"], business_emails=["a@b.c"])


def test_paginate_follows_cursors_with_identical_arguments():
    pages = {None: {"job_listings": [1, 2], "next_cursor": "c1"}, "c1": {"job_listings": [3], "next_cursor": None}}
    got = list(cd.paginate(lambda cursor=None, **kw: pages[cursor], "job_listings", 10, limit=2))
    assert got == [1, 2, 3]
    assert list(cd.paginate(lambda cursor=None, **kw: pages[cursor], "job_listings", 2, limit=2)) == [1, 2]


# ------------------------------------------------------------------ the SF Series A task
def company(i, hq="San Francisco, California, United States"):
    return {"crustdata_company_id": i, "basic_info": {"name": f"Co{i}", "primary_domain": f"co{i}.ai"},
            "locations": {"headquarters": hq, "city": hq.split(",")[0]},
            "funding": {"last_round_type": "series_a", "last_round_amount_usd": 12_000_000 + i, "last_fundraise_date": "2026-03-01"},
            "headcount": {"total": 20 + i}}


def founder(name, url):
    return {"basic_profile": {"name": name, "current_title": "Co-founder & CEO"},
            "social_handles": {"professional_network_identifier": {"profile_url": url}}}


def test_filters_use_documented_names_operators_and_date_format():
    plan = leads.plan_requests(today=date(2026, 12, 6), categories=["Artificial Intelligence"])
    conds = plan["company_search"]["filters"]["conditions"]
    assert {"field": "funding.last_round_type", "type": "in", "value": ["series_a"]} in conds
    assert {"field": "funding.last_fundraise_date", "type": "=>", "value": "2025-12-06"} in conds
    assert {"field": "locations.city", "type": "=", "value": "San Francisco"} in conds
    assert plan["company_search"]["sorts"] == [{"field": "funding.last_fundraise_date", "order": "desc"}]


def test_find_leads_searches_then_enriches_only_the_survivors(monkeypatch):
    sent = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        sent.append((req.url.path, body))
        if req.url.path.endswith("/autocomplete"):
            return httpx.Response(200, json={"suggestions": [{"value": body["query"]}]})
        if req.url.path == "/company/search":
            return httpx.Response(200, json={"companies": [company(1), company(2, "Oakland, California, United States"), company(3)]})
        if req.url.path == "/company/enrich":
            return httpx.Response(200, json=[{"matches": [{"company_data": {"crustdata_company_id": 1, "people": {"founders": [founder("Ada", "https://www.linkedin.com/in/ada")]}}},
                                                          ]}, {"matches": [{"company_data": {"crustdata_company_id": 3, "people": {"founders": []}}}]}])
        if req.url.path == "/person/search":
            return httpx.Response(200, json={"profiles": [founder("Bo", "https://www.linkedin.com/in/bo")]})
        raise AssertionError(req.url.path)

    c, _ = client_with(handler)
    out = leads.find_leads(c, want=10, today=date(2026, 12, 6))
    assert [l.name for l in out] == ["Co1", "Co3"]  # Oakland is filtered out client-side
    assert out[0].round_amount_usd == 12_000_001 and out[0].headcount == 21
    assert out[0].founders[0].linkedin_url == "https://www.linkedin.com/in/ada"
    assert out[1].founders[0].name == "Bo"  # no founder on enrich, so the Owner / Partner search filled it in
    enrich = next(b for p, b in sent if p == "/company/enrich")
    assert enrich == {"crustdata_company_ids": [1, 3], "fields": ["people"]}


def test_budget_guard_stops_before_enriching():
    def handler(req):
        if req.url.path.endswith("/autocomplete"):
            return httpx.Response(200, json={"suggestions": [{"value": "Artificial Intelligence"}]})
        return httpx.Response(200, json={"companies": [company(i) for i in range(1, 6)]})

    c, _ = client_with(handler)
    with pytest.raises(cd.CreditBudgetExceeded, match="budget"):
        leads.find_leads(c, want=5, max_credits=5.0)


def test_table_renders_missing_values():
    text = leads.table([leads.Lead(1, "Co", "co.ai", "San Francisco", "series_a", 12_500_000, "2026-03-01", None, [leads.Founder("Ada", None, None)])])
    assert "$12.5M" in text and "Ada (no URL)" in text and "—" in text
