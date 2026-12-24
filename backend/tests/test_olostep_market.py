"""Olostep market intelligence: client parsing, the market adapter (live path with a fake client, simulated path),
deterministic benchmarking and the decision-engine rule it feeds."""
import pytest

from app.core.config import settings
from app.decisions.engine import DecisionConfig, decide
from app.integrations import adapters, olostep
from app.integrations.adapters import MarketIntelAdapter
from app.integrations.errors import IntegrationTimeout
from app.services import market_benchmark
from app.services.policy_engine import PolicyReport


def test_parse_json_content_handles_strings_fences_and_objects():
    assert olostep.parse_json_content('{"a": 1}') == {"a": 1}
    assert olostep.parse_json_content('```json\n{"a": 1}\n```') == {"a": 1}
    assert olostep.parse_json_content({"a": 1}) == {"a": 1}
    assert olostep.parse_json_content("plain text") == "plain text"
    assert olostep.parse_json_content(None) is None


def test_clean_sources_keeps_only_http_urls_and_dedupes():
    got = olostep.clean_sources(["https://a.example/x", "javascript:alert(1)", "https://a.example/x", 5, "http://b.example"])
    assert got == ["https://a.example/x", "http://b.example"]


@pytest.mark.parametrize("raw,expected", [("₹82,000", 82000), ("Rs. 82000", 82000), ("82k", 82000), ("1.5 lakh", 150000),
                                          (82000, 82000), (0, None), ("n/a", None), (True, None), (None, None),
                                          ("16GB product, ₹80,000", None), ("70,000 - 90,000", None)])
def test_parse_amount(raw, expected):
    assert olostep.parse_amount(raw) == expected


def _price(typical=80000, delivery="olostep", verified=True):
    return {"delivery": delivery, "typical": typical, "low": typical * 0.9, "high": typical * 1.1, "verified": verified}


def test_assess_flags_live_prices_outside_tolerance():
    live = market_benchmark.assess(110000, _price(), None, 25)
    assert live["verdict"] == "above_market" and live["flag"] is True and live["delta_pct"] == 37.5
    simulated = market_benchmark.assess(110000, _price(delivery="simulated"), None, 25)
    assert simulated["verdict"] == "above_market" and simulated["flag"] is False  # simulated evidence never changes outcomes


def test_assess_flags_live_prices_below_market():
    live = market_benchmark.assess(55000, _price(), None, 25)
    assert live["verdict"] == "below_market" and live["flag"] is True and live["delta_pct"] == -31.2
    assert market_benchmark.assess(55000, _price(delivery="simulated"), None, 25)["flag"] is False
    edge = market_benchmark.assess(60000, _price(), None, 25)  # exactly at the tolerance
    assert edge["verdict"] == "in_line" and edge["flag"] is False


def test_assess_in_line_unverified_and_negative_signals():
    assert market_benchmark.assess(82000, _price(), None, 25)["verdict"] == "in_line"
    unverified = market_benchmark.assess(82000, _price(verified=False), None, 25)
    assert unverified["verdict"] == "unverified" and unverified["flag"] is False
    bad = market_benchmark.assess(82000, _price(), {"delivery": "olostep", "sentiment": "negative", "risk_flags": ["fraud complaints"]}, 25)
    assert bad["flag"] is True and bad["negative_signals"] is True


class FakeClient:
    """``pages`` maps url -> page text. By default the cited page quotes every figure the model reported."""

    def __init__(self, data, sources=("https://shop.example/laptops",), pages=None):
        self.data, self.sources, self.tasks = data, list(sources), []
        default = " ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in data.values()) if isinstance(data, dict) else ""
        self.pages = pages if pages is not None else {u: default for u in self.sources}

    def scrape_markdown(self, url):
        if url not in self.pages:
            raise IntegrationTimeout("page unavailable")
        return {"id": "scrape_1", "url": url, "markdown": self.pages[url], "title": None}

    def answer(self, task, json_format=None):
        self.tasks.append(task)
        return {"id": "answer_1", "data": self.data, "sources": self.sources}


@pytest.fixture()
def live(monkeypatch):
    monkeypatch.setattr(settings, "olostep_api_key", "test-key")
    return monkeypatch


def test_research_price_live_returns_verified_numbers(live):
    live.setattr(olostep, "OlostepClient", lambda: FakeClient({"low_price_inr": "70,000", "typical_price_inr": 80000, "high_price_inr": "₹95,000", "notes": "ok"}))
    out = MarketIntelAdapter(None).research_price(1, "laptop", "laptop")
    assert out["delivery"] == "olostep" and out["verified"] and (out["low"], out["typical"], out["high"]) == (70000, 80000, 95000)
    assert out["sources"] == ["https://shop.example/laptops"]


def test_research_price_live_discards_uncited_or_unsupported_figures(live):
    data = {"low_price_inr": 1, "typical_price_inr": 80000, "high_price_inr": 2}
    live.setattr(olostep, "OlostepClient", lambda: FakeClient(data, pages={"https://shop.example/laptops": "Laptops from 70,000"}))
    out = MarketIntelAdapter(None).research_price(1, "laptop", "laptop")
    assert out["verified"] is False and out["typical"] is None  # the cited page never mentions 80,000
    live.setattr(olostep, "OlostepClient", lambda: FakeClient(data, pages={}))  # page cannot be read at all
    out = MarketIntelAdapter(None).research_price(1, "laptop", "laptop")
    assert out["verified"] is False and out["evidence"] == [{"url": "https://shop.example/laptops", "readable": False, "found": []}]
    live.setattr(olostep, "OlostepClient", lambda: FakeClient({"typical_price_inr": 80000}, sources=[]))
    out = MarketIntelAdapter(None).research_price(1, "laptop", "laptop")
    assert out["verified"] is False and out["typical"] is None


def test_vendor_signals_live_sanitises_output(live):
    live.setattr(olostep, "OlostepClient", lambda: FakeClient({"sentiment": "Negative", "summary": "x" * 900, "risk_flags": ["late deliveries", "", None]}))
    out = MarketIntelAdapter(None).vendor_signals("Acme")
    assert out["sentiment"] == "negative" and len(out["summary"]) == 500 and out["risk_flags"] == ["late deliveries"]
    live.setattr(olostep, "OlostepClient", lambda: FakeClient({"sentiment": "<script>"}))
    assert MarketIntelAdapter(None).vendor_signals("Acme")["sentiment"] == "neutral"


def test_simulated_mode_needs_no_key_and_is_labelled(monkeypatch):
    monkeypatch.setattr(settings, "olostep_api_key", "")
    out = MarketIntelAdapter(None).vendor_signals("Acme")
    assert out["delivery"] == "simulated" and out["risk_flags"] == []


def test_live_health_reports_failure(live):
    class Down:
        def health(self):
            raise IntegrationTimeout("slow")

    live.setattr(olostep, "OlostepClient", Down)
    assert MarketIntelAdapter(None).health()["ok"] is False


def test_decision_engine_market_rule_escalates_to_review_only_when_flagged():
    cfg, report = DecisionConfig(), PolicyReport(results=[])
    base = {"amount": 10_000, "budget": 100_000, "vendor_approved": True, "price_delta_pct": 0, "anomaly_accepted": False, "grant": None}
    assert decide(base, report, cfg).level == 1
    assert not any(t["rule"] == "market_evidence" for t in decide(base, report, cfg).trace)  # absent unless supplied
    assert decide({**base, "market_flag": False}, report, cfg).level == 1
    flagged = decide({**base, "market_flag": True, "market_reason": "37% above market"}, report, cfg)
    assert flagged.level == 2 and any("37% above market" in r for r in flagged.reasons)


def test_adapter_registered_and_tool_scope_granted():
    from app.agents.tools import TOOLS
    from app.workflows.procurement import AGENT_SCOPES

    assert adapters.ADAPTER_CLASSES["market_intel"] is MarketIntelAdapter
    assert {TOOLS["market.research_price"].scope, TOOLS["market.vendor_signals"].scope} == {"market:read"} <= AGENT_SCOPES


# ---------------------------------------------------------------- the market_check step inside the real workflow
from app.models import AuditEvent  # noqa: E402
from app.workflows import engine as wf_engine  # noqa: E402
from tests.helpers import play_vendor, ROUTINE, run_request  # noqa: E402


def _step(db, wf, key):
    return next(s for s in wf_engine.steps_of(db, wf) if s.key == key)


def _audit_actions(db, wf):
    return {a.action for a in db.query(AuditEvent).filter(AuditEvent.workflow_id == wf.id)}


def test_workflow_runs_market_step_in_simulated_mode_without_changing_outcome(db, users, monkeypatch):
    monkeypatch.setattr(settings, "olostep_api_key", "")
    wf = run_request(db, users, ROUTINE)
    step = _step(db, wf, "market_check")
    assert step.status == "completed" and step.output["engine"] == "simulated" and step.output["flag"] is False
    assert play_vendor(db, wf).status == "completed"  # a routine order stays fully autonomous
    assert "market.benchmarked" in _audit_actions(db, wf)


def test_live_evidence_of_overpricing_escalates_to_human_review(db, users, live):
    live.setattr(olostep, "OlostepClient",
                 lambda: FakeClient({"low_price_inr": 100, "typical_price_inr": 150, "high_price_inr": 200}))
    wf = run_request(db, users, ROUTINE)
    step = _step(db, wf, "market_check")
    assert step.output["assessment"]["verdict"] == "above_market" and step.output["flag"] is True
    assert wf.status == "waiting_human"
    decision = _step(db, wf, "decision").output
    assert decision["level"] == 2
    assert any(t["rule"] == "market_evidence" and t["matched"] for t in decision["trace"])


def test_live_evidence_of_underpricing_escalates_to_human_review(db, users, live):
    live.setattr(olostep, "OlostepClient",
                 lambda: FakeClient({"low_price_inr": 800_000, "typical_price_inr": 900_000, "high_price_inr": 1_000_000}))
    wf = run_request(db, users, ROUTINE)
    step = _step(db, wf, "market_check")
    assert step.output["assessment"]["verdict"] == "below_market" and step.output["flag"] is True
    assert wf.status == "waiting_human"
    assert _step(db, wf, "decision").output["level"] == 2


def test_unavailable_research_is_skipped_and_workflow_completes(db, users, live):
    from app.integrations.errors import IntegrationUnavailable

    class Down:
        def answer(self, *a, **k):
            raise IntegrationUnavailable("Olostep rejected the API key or the account is out of credits")

    live.setattr(olostep, "OlostepClient", Down)
    wf = run_request(db, users, ROUTINE)
    step = _step(db, wf, "market_check")
    assert step.status == "skipped" and play_vendor(db, wf).status == "completed"
    assert wf.context["market"]["status"] == "unavailable"


def test_research_price_keeps_only_figures_found_in_the_cited_pages(live):
    data = {"low_price_inr": 70000, "typical_price_inr": 80000, "high_price_inr": 95000}
    live.setattr(olostep, "OlostepClient", lambda: FakeClient(data, pages={"https://shop.example/laptops": "Our price: ₹80,000 (was 99,999)"}))
    out = MarketIntelAdapter(None).research_price(1, "laptop", "laptop")
    assert out["verified"] and out["typical"] == 80000 and out["low"] is None and out["high"] is None
    assert out["evidence"] == [{"url": "https://shop.example/laptops", "readable": True, "found": ["typical"]}]


@pytest.mark.parametrize("text,amount,expected", [
    ("Price ₹82,000 incl. GST", 82000, True), ("Price 82000", 82000, True), ("₹1,00,000 only", 100000, True), ("₹100,000", 100000, True),
    ("Price ₹82,000.00", 82000, True), ("SKU 182,000", 82000, False), ("₹82,0001", 82000, False), ("from 8,200", 82000, False),
    ("", 82000, False), ("anything", 0, False)])
def test_price_in_text(text, amount, expected):
    assert olostep.price_in_text(text, amount) is expected
