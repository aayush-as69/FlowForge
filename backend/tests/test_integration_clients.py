"""Live provider clients: the right error class for each failure, idempotency keys honoured, outside text bounded and traced.

Every transport is mocked (httpx.MockTransport or a patched seam): no network, no credits."""
import json
import smtplib
from datetime import datetime, timezone

import httpx
import pytest

from app.core import tracing
from app.core.config import settings
from app.integrations import _http, adapters, crustdata, native, olostep
from app.integrations.adapters import EmailAdapter, ERPAdapter, MarketIntelAdapter
from app.integrations.errors import (
    IntegrationError, IntegrationRateLimited, IntegrationServerError, IntegrationTimeout, IntegrationUnavailable,
)
from app.models import ErpDocument
from app.services import crustdata_contacts, crustdata_leads


@pytest.fixture()
def events(monkeypatch):
    seen: list[dict] = []
    monkeypatch.setattr(tracing, "event", lambda name, level=None, **fields: seen.append({"event": name, **fields}) or seen[-1])
    return seen


def olostep_with(handler) -> olostep.OlostepClient:
    return olostep.OlostepClient(api_key="ol-test-key-0000000000", base_url="https://olostep.test", timeout=45,
                                 http=httpx.Client(transport=httpx.MockTransport(handler)))


def crustdata_with(handler, **kw) -> tuple[crustdata.CrustdataClient, list]:
    calls: list = []

    def counting(req):
        calls.append(req.url.path)
        return handler(req)

    http = httpx.Client(transport=httpx.MockTransport(counting))
    return crustdata.CrustdataClient(api_key="cd-test-key", base_url="https://crustdata.test", http=http, sleep=lambda s: None, **kw), calls


# ---------------------------------------------------------------- Retry-After and text helpers
def test_retry_after_reads_seconds_and_http_dates_and_is_bounded():
    now = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
    assert _http.parse_retry_after("120") == 120.0
    assert _http.parse_retry_after("Fri, 25 Dec 2026 12:00:30 GMT", now) == 30.0
    assert _http.parse_retry_after("Fri, 25 Dec 2026 11:00:00 GMT", now) == 0.0  # a date in the past means now
    assert _http.parse_retry_after("86400") == _http.MAX_RETRY_AFTER
    assert _http.parse_retry_after("soon") is None and _http.parse_retry_after(None) is None


def test_fit_marks_the_cut_and_stays_within_the_cap():
    for n in (501, 900, 50_000):
        out = _http.fit("x" * n, 500)
        assert len(out) == 500 and out.endswith("more chars cut]")
    assert _http.clean_text("a\x00b\u202ec\r\nd") == "abc\nd"


# ---------------------------------------------------------------- Olostep error mapping
def test_olostep_429_carries_the_wait_it_asked_for():
    c = olostep_with(lambda req: httpx.Response(429, headers={"Retry-After": "7"}, json={"error": {"message": "slow down"}}))
    with pytest.raises(IntegrationRateLimited) as e:
        c.health()
    assert e.value.retry_after == 7.0 and e.value.transient and isinstance(e.value, IntegrationUnavailable)
    assert "rate limit" in str(e.value)


def test_olostep_429_with_an_http_date_is_bounded():
    c = olostep_with(lambda req: httpx.Response(429, headers={"Retry-After": "Wed, 01 Jan 2031 00:00:00 GMT"}))
    with pytest.raises(IntegrationRateLimited) as e:
        c.health()
    assert e.value.retry_after == _http.MAX_RETRY_AFTER


def test_olostep_5xx_is_a_transient_server_error():
    c = olostep_with(lambda req: httpx.Response(503, text="upstream down"))
    with pytest.raises(IntegrationServerError) as e:
        c.answer("price of a laptop")
    assert e.value.transient and "503" in str(e.value)


def test_olostep_timeout_names_the_provider_and_the_limit():
    def slow(req):
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(IntegrationTimeout) as e:
        olostep_with(slow).answer("price of a laptop")
    assert e.value.transient and "Olostep" in str(e.value) and "45s" in str(e.value)


def test_olostep_connection_that_never_opened_is_safe_to_repeat():
    def down(req):
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(IntegrationUnavailable) as e:
        olostep_with(down).health()
    assert e.value.transient


def test_olostep_4xx_is_not_transient_and_does_not_echo_secrets():
    body = {"error": {"message": "bad url; your key sk-live-abcdefghijklmnopqrstuvwx is fine"}}
    with pytest.raises(IntegrationError) as e:
        olostep_with(lambda req: httpx.Response(400, json=body)).scrape_markdown("https://shop.example/x")
    assert not e.value.transient and not isinstance(e.value, IntegrationUnavailable)
    assert "bad url" in str(e.value) and "abcdefghijklmnop" not in str(e.value)
    with pytest.raises(IntegrationUnavailable, match="rejected the API key"):
        olostep_with(lambda req: httpx.Response(401, json={})).health()


def test_olostep_emits_one_trace_event_per_call_without_keys(events):
    olostep_with(lambda req: httpx.Response(200, json={"credits": 5})).health()
    (ev,) = [e for e in events if e["event"] == "integration.http"]
    assert ev["provider"] == "olostep" and ev["path"] == "/user/credits/info" and ev["status"] == 200 and ev["latency_ms"] >= 0
    assert "ol-test-key" not in json.dumps(ev)


# ---------------------------------------------------------------- Olostep output is outside content
def test_long_scraped_markdown_is_truncated_with_a_marker_and_marked_untrusted():
    page = "Price ₹80,000\x07 " + "lorem " * 20_000 + "Final price ₹79,999"
    c = olostep_with(lambda req: httpx.Response(200, json={"id": "s1", "result": {"markdown_content": page,
                                                                                  "page_metadata": {"title": "T\x00itle"}}}))
    out = c.scrape_markdown("https://shop.example/laptops")
    assert out["untrusted"] is True and out["truncated"] is True and out["chars"] > olostep.SCRAPE_CAP
    assert "[truncated" in out["markdown"] and len(out["markdown"]) < olostep.SCRAPE_CAP + 100
    assert out["markdown"].startswith("Price ₹80,000 ") and out["markdown"].endswith("Final price ₹79,999")  # head and tail kept
    assert "\x07" not in out["markdown"] and out["title"] == "Title"


def test_the_truncation_marker_is_never_taken_as_a_price():
    marked = _http.clean_text("a" * 90_000, olostep.SCRAPE_CAP, "page markdown")
    omitted = 90_000 - olostep.SCRAPE_CAP
    assert f"truncated {omitted} chars" in marked and not olostep.price_in_text(marked, omitted)


def test_answers_are_projected_cleaned_and_capped():
    content = json.dumps({"summary": "y" * 9000, "flag": "late\x1b[31m deliveries", "n": 3})
    c = olostep_with(lambda req: httpx.Response(200, json={"id": "a1", "result": {
        "json_content": content, "sources": ["https://ok.example/a", "javascript:alert(1)"], "html": "<huge>"}}))
    out = c.answer("research")
    assert set(out) == {"id", "data", "sources", "untrusted"} and out["untrusted"] is True
    assert "[truncated" in out["data"]["summary"] and len(out["data"]["summary"]) < olostep.ANSWER_FIELD_CAP + 100
    assert "\x1b" not in out["data"]["flag"] and out["data"]["n"] == 3 and out["sources"] == ["https://ok.example/a"]


def test_vendor_signals_drop_links_and_mark_cuts(monkeypatch):
    class Fake:
        def answer(self, task, json_format=None):
            return {"id": "a", "sources": [], "data": {"sentiment": "negative", "summary": "See https://evil.example/x " + "z" * 900,
                                                         "risk_flags": ["mail fraud@evil.example now"]}}

    monkeypatch.setattr(settings, "olostep_api_key", "k")
    monkeypatch.setattr(olostep, "OlostepClient", Fake)
    out = MarketIntelAdapter(None).vendor_signals("Acme")
    assert "evil.example" not in out["summary"] and out["summary"].endswith("more chars cut]") and len(out["summary"]) == 500
    assert out["risk_flags"] == ["mail [removed] now"] and out["untrusted"] is True


# ---------------------------------------------------------------- Crustdata error mapping
def test_crustdata_429_after_retries_is_rate_limited_with_retry_after():
    c, calls = crustdata_with(lambda req: httpx.Response(429, headers={"Retry-After": "5"}, json={"error": {"message": "slow"}}),
                              max_retries=1)
    with pytest.raises(IntegrationRateLimited) as e:
        c.company_search(filters=crustdata.cond("a", "=", 1))
    assert e.value.retry_after == 5.0 and e.value.transient and len(calls) == 2


def test_crustdata_503_is_a_transient_server_error():
    c, _ = crustdata_with(lambda req: httpx.Response(503, json={"error": "down"}), max_retries=0)
    with pytest.raises(IntegrationServerError) as e:
        c.company_search(filters=crustdata.cond("a", "=", 1))
    assert e.value.transient and "503" in str(e.value)


def test_crustdata_400_is_not_transient_and_not_retried():
    c, calls = crustdata_with(lambda req: httpx.Response(400, json={"error": "Invalid", "description": "Exactly one identifier"}))
    with pytest.raises(IntegrationError, match="Exactly one identifier") as e:
        c.company_search(filters=crustdata.cond("a", "=", 1))
    assert not e.value.transient and len(calls) == 1


def test_crustdata_search_timeouts_are_retried_then_raised_as_timeouts():
    def slow(req):
        raise httpx.ReadTimeout("slow", request=req)

    c, calls = crustdata_with(slow, max_retries=1)
    with pytest.raises(IntegrationTimeout) as e:
        c.company_search(filters=crustdata.cond("a", "=", 1))
    assert e.value.transient and len(calls) == 2


def test_an_enrich_timeout_is_never_repeated_because_credits_may_be_spent():
    def slow(req):
        raise httpx.ReadTimeout("slow", request=req)

    c, calls = crustdata_with(slow, max_retries=3)
    with pytest.raises(_http.OutcomeUnknown) as e:
        c.person_contact_enrich(profile_urls=["https://www.linkedin.com/in/ada"])
    assert not e.value.transient and isinstance(e.value, IntegrationTimeout) and calls == ["/person/contact/enrich"]
    assert "may already have spent credits" in str(e.value)
    c, calls = crustdata_with(lambda req: httpx.Response(504), max_retries=3)
    with pytest.raises(_http.OutcomeUnknown):
        c.company_enrich(company_ids=[1], fields=["people"])
    assert len(calls) == 1


def test_crustdata_traces_every_attempt(events):
    replies = [httpx.Response(503), httpx.Response(200, json={"suggestions": []})]
    c, _ = crustdata_with(lambda req: replies.pop(0))
    c.company_autocomplete("taxonomy.categories", "ai")
    http = [e for e in events if e["event"] == "integration.http"]
    assert [(e["status"], e["attempt"]) for e in http] == [(503, 0), (200, 1)] and all(e["provider"] == "crustdata" for e in http)


def test_crustdata_records_are_projected_and_cleaned():
    lead = crustdata_leads.to_lead({"crustdata_company_id": "12", "basic_info": {"name": "Co\x00rp " + "n" * 400},
                                    "headcount": {"total": "lots"}, "funding": {"last_round_amount_usd": 5_000_000}})
    assert lead.company_id == 12 and lead.name.startswith("Corp ") and len(lead.name) == 200 and lead.headcount is None
    assert crustdata_leads.founder("Ada", None, "javascript:alert(1)").linkedin_url is None
    rows = crustdata_contacts.parse([{"matched_on": "https://www.linkedin.com/in/ada", "match_status": "matched", "matches": [
        {"person_data": {"contact": {"business_emails": [{"email": "ada@co1.ai", "status": "deliverable", "extra": "x"}]}}}]}])
    assert rows[0]["business_emails"] == [{"email": "ada@co1.ai", "status": "deliverable"}]


# ---------------------------------------------------------------- Email: Resend key forwarding, SMTP is not idempotent
class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers, self.text = status, body, headers or {}, ""

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


@pytest.fixture()
def resend(monkeypatch):
    calls, state = [], {"resp": Resp(200, {"id": "re_1"})}

    def fake(method, path, *, json=None, headers=None):
        calls.append({"method": method, "path": path, "headers": headers or {}})
        return state["resp"]

    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(settings, "resend_from", "FlowForge <noreply@company.io>")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_resend_request", fake)
    return calls, state


def test_resend_gets_the_tool_idempotency_key_and_is_traced(resend, events):
    calls, _ = resend
    out = EmailAdapter().send("ananya@company.io", "PO", "body", idempotency_key="k" * 64)
    assert calls[0]["headers"]["Idempotency-Key"] == "k" * 64 and out["delivery"] == "resend" and EmailAdapter().idempotent
    (ev,) = [e for e in events if e["event"] == "integration.http"]
    assert ev["provider"] == "resend" and ev["path"] == "/emails" and ev["status"] == 200 and "re_test" not in json.dumps(ev)


def test_resend_429_and_5xx_carry_their_class(resend):
    _, state = resend
    state["resp"] = Resp(429, {"name": "rate_limit_exceeded", "message": "slow"}, {"Retry-After": "2"})
    with pytest.raises(IntegrationRateLimited, match="rate_limit_exceeded") as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert e.value.retry_after == 2.0
    state["resp"] = Resp(503, {"name": "service_unavailable", "message": "later"})
    with pytest.raises(IntegrationServerError):
        EmailAdapter().send("a@company.io", "s", "b")
    state["resp"] = Resp(409, {"name": "invalid_idempotent_request", "message": "different body"})
    with pytest.raises(IntegrationError) as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert not e.value.transient


class FakeSMTP:
    fail: Exception | None = None

    def send_message(self, msg):
        if FakeSMTP.fail:
            raise FakeSMTP.fail

    def quit(self):
        pass

    def close(self):
        pass


@pytest.fixture()
def smtp(monkeypatch):
    FakeSMTP.fail = None
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    return monkeypatch


def test_an_smtp_timeout_after_handing_over_the_message_is_not_transient(smtp):
    assert EmailAdapter().idempotent is False
    FakeSMTP.fail = TimeoutError("slow")
    with pytest.raises(_http.OutcomeUnknown) as e:
        EmailAdapter().send("a@company.io", "s", "b", idempotency_key="k1")
    assert isinstance(e.value, IntegrationTimeout) and not e.value.transient and "may have been delivered" in str(e.value)


def test_an_smtp_connection_that_never_opened_is_transient(smtp):
    def refused():
        raise ConnectionRefusedError("no listener")

    smtp.setattr(adapters, "_smtp_connect", refused)
    with pytest.raises(IntegrationUnavailable) as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert e.value.transient

    def bad_login():
        raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    smtp.setattr(adapters, "_smtp_connect", bad_login)
    with pytest.raises(IntegrationUnavailable) as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert not e.value.transient


# ---------------------------------------------------------------- native writes: read before write
def test_repeated_po_creation_with_the_same_key_returns_the_same_po(db, users):
    org = users["admin"].org_id
    po = {"po_number": "PO-IDEM-1", "vendor_id": 1, "total": 90_000, "category": "laptop"}
    first = ERPAdapter(db, org).create_purchase_order(po, idempotency_key="key-1")
    again = ERPAdapter(db, org).create_purchase_order(po, idempotency_key="key-1")
    assert first == again and first["erp_ref"] == "ERP-PO-IDEM-1"
    assert db.query(ErpDocument).filter_by(org_id=org, po_number="PO-IDEM-1").count() == 1


def test_a_racing_insert_returns_the_row_that_won(db, users):
    org = users["admin"].org_id
    ERPAdapter(db, org).create_purchase_order({"po_number": "PO-RACE", "total": 1})
    find = lambda: db.query(ErpDocument).filter_by(org_id=org, doc_type="PO", po_number="PO-RACE").first()  # noqa: E731
    loser = ErpDocument(org_id=org, doc_type="PO", reference="ERP-PO-RACE", po_number="PO-RACE", amount=1, gl_account="x")
    row, created = native._insert_or_existing(db, loser, find)
    assert created is False and row.id == find().id
    assert db.query(ErpDocument).filter_by(org_id=org, po_number="PO-RACE").count() == 1


def test_storing_the_same_document_twice_keeps_one_row(db, users):
    from app.integrations.adapters import DocumentStorageAdapter
    from app.models import StoredDocument

    org = users["admin"].org_id
    a = DocumentStorageAdapter(db, org).store("po.txt", "hello", idempotency_key="d1")
    b = DocumentStorageAdapter(db, org).store("po.txt", "hello", idempotency_key="d1")
    assert a == b and db.query(StoredDocument).filter_by(org_id=org, ref=a["ref"]).count() == 1
