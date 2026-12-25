"""The plan is specific to the request, execution follows it, and a model can add to it but never weaken it."""
import json

from app.agents import llm, planner
from app.services import requests as rs
from app.workflows import engine

from tests.helpers import LAPTOP_REQUEST, NETWORK_REQUEST, ROUTINE


def start(db, users, text):
    req = rs.create_request(db, users["requester"], text=text, fields=None, source="text", demo_faults=[])
    return rs.start_workflow(db, req, users["requester"], step_delay=0)


def by_step(wf):
    return {p["step"]: p for p in wf.plan}


def model_says(monkeypatch, data):
    """The provider answers every call with ``data``, so the reply goes through the harness's validation."""
    reply = {"choices": [{"message": {"content": json.dumps(data)}, "finish_reason": "stop"}]}
    monkeypatch.setattr(llm, "_transport", lambda payload, timeout: reply)


SMALL = "Need 1 27-inch monitor for the design team. Budget ₹40,000. Purpose: replacement"


def small_order(db, users):
    """One unit from a vendor charging its usual price, under half the automatic limit."""
    from app.models import Vendor

    for v in db.query(Vendor):
        v.catalog = {**v.catalog, "monitor": 20_000}
        v.historical_avg = {**v.historical_avg, "monitor": 20_000}
    db.commit()
    return start(db, users, SMALL)


def test_different_requests_get_different_plans(db, users):
    laptop, network, routine = (by_step(start(db, users, t)) for t in (LAPTOP_REQUEST, NETWORK_REQUEST, ROUTINE))
    assert "verify the new joiner" in laptop["policy_check"]["intent"] and "no HR check" in routine["policy_check"]["intent"]
    assert network["approval"]["mode"] == "run" and "admin" in network["approval"]["intent"]
    assert routine["approval"]["mode"] == "skip"
    assert any("above its usual price" in r for r in laptop["vendor_evaluation"]["risks"])


def test_the_forecast_matches_what_then_happens(db, users):
    wf = start(db, users, NETWORK_REQUEST)
    engine.run(db, wf.id)
    db.refresh(wf)
    decision = next(s for s in engine.steps_of(db, wf) if s.key == "decision").output
    assert f"level {decision['level']}" in by_step(wf)["approval"]["intent"] and decision["required_role"] in by_step(wf)["approval"]["intent"]


def test_a_small_order_at_the_usual_price_skips_outside_research(db, users):
    wf = small_order(db, users)
    assert by_step(wf)["market_check"]["mode"] == "skip"
    engine.run(db, wf.id)
    step = next(s for s in engine.steps_of(db, wf) if s.key == "market_check")
    assert step.status == "skipped" and step.output["status"] == "not_needed"


def test_a_planned_skip_is_ignored_if_the_offer_no_longer_justifies_it(db, users):
    from app.models import Vendor

    wf = small_order(db, users)
    for v in db.query(Vendor):  # prices move after the plan was made
        v.catalog = {**v.catalog, "monitor": 22_000}
    db.commit()
    engine.run(db, wf.id)
    assert next(s for s in engine.steps_of(db, wf) if s.key == "market_check").status == "completed"


def test_model_advice_can_add_a_check_but_not_remove_one(db, users, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    advice = {"notes": {"vendor_evaluation": "Ask about stands", "made_up_step": "x"}, "risks": ["Colour accuracy"], "request_market_check": True,
              "skip": ["approval"], "approval": "skip"}
    model_says(monkeypatch, advice)
    wf = small_order(db, users)
    plan, by = planner.refine(wf.plan, wf.request)
    got = {p["step"]: p for p in plan}
    assert by.startswith("rules + llm") and got["market_check"]["mode"] == "run" and got["vendor_evaluation"]["note"] == "Ask about stands"
    assert "Colour accuracy" in got["vendor_evaluation"]["risks"] and set(got) == set(by_step(wf))

    big = start(db, users, NETWORK_REQUEST)
    model_says(monkeypatch, {**advice, "request_market_check": False})
    kept = {p["step"]: p["mode"] for p in planner.refine(big.plan, big.request)[0]}
    assert kept["market_check"] == "run" and kept["approval"] == "run"


def test_unusable_model_output_falls_back_to_the_rules(db, users, monkeypatch):
    wf = start(db, users, ROUTINE)
    monkeypatch.setattr(llm, "available", lambda: True)
    for bad in (None, {"notes": "everything is fine"}, {"risks": 3}):
        model_says(monkeypatch, bad)
        assert planner.refine(wf.plan, wf.request) == (wf.plan, "rules")
