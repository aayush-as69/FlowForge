"""Workflow planner.

The plan is worked out for each request from what is true right now: the policies, the vendors who can supply it, their
prices against its budget, and its deadline. It says which checks will run, who will probably have to approve and what
could go wrong, and `market_check` follows it.

When a language model is configured it may add notes, name risks and ask for an extra check. It cannot drop a check, change
a limit or skip an approval: its answer is validated and anything else in it is ignored."""
from __future__ import annotations

import json

from pydantic import BaseModel, Field
from sqlalchemy.orm import object_session

from app.agents import llm, prompting
from app.core.config import settings
from app.core.db import utcnow
from app.decisions.engine import DecisionConfig, decide
from app.models import Policy, Vendor
from app.services import policy_engine, vendor_scoring
from app.services.policy_engine import inr

NEW_HIRE_WORDS = ("new employee", "new hire", "joining", "onboard", "joiner")
SMALL_ORDER_SHARE = 0.5  # of the autonomous limit
STEADY_PRICE_PCT = 5.0
TIGHT_DAYS = 3
THIN_MARGIN = 0.1


def needs_hr_check(purpose: str | None) -> bool:
    text = (purpose or "").lower()
    return any(w in text for w in NEW_HIRE_WORDS)


def needs_market_check(total: int, price_delta_pct: float | None, cfg: DecisionConfig) -> bool:
    """Outside research costs time and credits. A small order at the vendor's usual price does not need it."""
    small = total <= cfg.auto_limit * SMALL_ORDER_SHARE
    steady = price_delta_pct is not None and abs(price_delta_pct) <= STEADY_PRICE_PCT
    return not (small and steady)


def _forecast(db, wf) -> dict:
    r = wf.request
    policies = db.query(Policy).filter(Policy.org_id == wf.org_id, Policy.function_key == "procurement").order_by(Policy.id).all()
    vendors = [{"id": v.id, "name": v.name, "approved": v.approved, "available": v.available, "catalog": v.catalog,
                "historical_avg": v.historical_avg, "rating": v.rating, "warranty_years": v.warranty_years,
                "delivery_days": v.delivery_days, "reliability_score": v.reliability_score, "compliance_score": v.compliance_score}
               for v in db.query(Vendor).filter(Vendor.org_id == wf.org_id).order_by(Vendor.id) if r.category in (v.catalog or {})]
    days = max((r.required_date - utcnow().date()).days, 0) if r.required_date else None
    weights = next((p.params.get("weights") for p in policies if p.rule_type == "vendor_scoring" and p.enabled), None)
    offers = vendor_scoring.evaluate_vendors(vendors, category=r.category, quantity=r.quantity or 1, budget=r.budget,
                                             days_until_required=days, weights=weights)
    eligible = [o for o in offers if o["eligible"]]
    best = eligible[0] if eligible else None
    cfg = DecisionConfig.from_policies(policies)
    decision = None
    if best:
        facts = {"category": r.category, "quantity": r.quantity, "budget": r.budget, "purpose": r.purpose, "requirements": r.requirements,
                 "required_date": r.required_date, "item": r.item, "hr_verified": True if needs_hr_check(r.purpose) else None,
                 "total": best["total"], "vendor": {"name": best["name"], "approved": best["approved"]}, "vendors_compared": len(eligible)}
        decision = decide({"amount": best["total"], "budget": r.budget, "vendor_approved": best["approved"],
                           "price_delta_pct": best["price_delta_pct"], "vendor_id": best["vendor_id"]},
                          policy_engine.evaluate(facts, policies), cfg)
    return {"offers": offers, "eligible": eligible, "best": best, "days": days, "cfg": cfg, "decision": decision}


def _risks(r, f: dict) -> list[str]:
    risks, best, cfg = [], f["best"], f["cfg"]
    if best is None:
        why = "; ".join(f"{o['name']}: {', '.join(o['reasons'])}" for o in f["offers"]) or f"nobody supplies {r.category}"
        return [f"No vendor currently fits this request ({why}), so a person will have to decide how to proceed"]
    if len(f["eligible"]) == 1:
        risks.append(f"{best['name']} is the only vendor that fits, so there is no fallback if they decline")
    if f["days"] is not None and f["days"] - best["delivery_days"] <= TIGHT_DAYS:
        risks.append(f"Tight schedule: {best['name']} needs {best['delivery_days']} days and the request is due in {f['days']}")
    if r.budget and best["total"] > r.budget * (1 - THIN_MARGIN):
        risks.append(f"Thin margin: the likely order is {inr(best['total'])} of a {inr(r.budget)} budget")
    if best["price_delta_pct"] is not None and best["price_delta_pct"] > cfg.anomaly_pct:
        risks.append(f"{best['name']} is {best['price_delta_pct']}% above its usual price, over the {cfg.anomaly_pct:g}% limit, so expect a price review")
    return risks


def build_plan(wf) -> list[dict]:
    r = wf.request
    if r is None:
        return []
    f = _forecast(object_session(wf), wf)
    best, eligible, cfg, decision = f["best"], f["eligible"], f["cfg"], f["decision"]
    hr = needs_hr_check(r.purpose)
    market = best is None or needs_market_check(best["total"], best["price_delta_pct"], cfg)
    due = f", due {r.required_date}" if r.required_date else ", no deadline given"
    names = ", ".join(o["name"] for o in eligible[:3])
    excluded = len(f["offers"]) - len(eligible)

    if best is None:
        vendors = f"Compare the {len(f['offers'])} vendor(s) listed for {r.category}; none fits today, so expect a review"
        approval_mode, approval = "conditional", "A person decides first, because no vendor fits yet"
    else:
        vendors = (f"Compare {names}" + (f" and {len(eligible) - 3} more" if len(eligible) > 3 else "")
                   + (f" ({excluded} ruled out already)" if excluded else "") + f"; {best['name']} leads at {inr(best['total'])}")
        if decision.level == 1:
            approval_mode, approval = "skip", f"Not expected: {inr(best['total'])} is within the {inr(cfg.auto_limit)} automatic limit"
        else:
            approval_mode, approval = "run", f"Ask the {decision.required_role} to approve about {inr(best['total'])} (level {decision.level})"

    def entry(step: str, intent: str, mode: str = "run") -> dict:
        return {"step": step, "intent": intent, "mode": mode}

    plan = [
        entry("ingest", f"Register the {r.source.replace('_', ' ')} request and archive the original"),
        entry("understand", f"Confirm {r.quantity}× {r.item or r.category}, budget {inr(r.budget)}{due}; look up {r.requester_name or r.requester.name}'s cost centre"),
        entry("policy_check", f"Check {r.category} against policy" + (" and verify the new joiner with HR" if hr else "; no HR check, the purpose is not a new hire")),
        entry("vendor_evaluation", vendors),
        entry("market_check", f"Research the going rate for {r.item or r.category}" + (f" and {best['name']}'s reputation" if best else "") if market
              else f"Skip outside research: a small order at {best['name']}'s usual price", "run" if market else "skip"),
        entry("decision", "Apply the decision rules to the chosen offer" + (f"; level {decision.level} expected" if decision else "")),
        entry("approval", approval, approval_mode),
        entry("purchase_order", f"Reserve the budget and send the order to {best['name'] if best else 'the chosen vendor'}"),
        entry("erp_update", "Post the order to the ERP"),
        entry("fulfillment", f"Wait for {best['name'] if best else 'the vendor'} to confirm a delivery date" + (f" by {r.required_date}" if r.required_date else "")),
        entry("verification", f"Wait for the delivery and the invoice, then match both against the order for {r.quantity} unit(s)"),
        entry("complete", "Close the request and record the outcome"),
    ]
    risks = _risks(r, f)
    if risks:
        plan[3]["risks"] = risks
    return plan


class _Advice(BaseModel):
    notes: dict[str, str] = Field(default_factory=dict)
    risks: list[str] = Field(default_factory=list)
    request_market_check: bool = False


NOTE_CHARS = 240

ADVICE_PROMPT = (
    "You review the plan for one purchase request before it runs. Return ONLY a JSON object with keys: notes (object from a plan step "
    "key to one short sentence of advice specific to this request; include only steps where you have something useful to say), risks "
    "(array of at most 3 short sentences naming concrete risks the plan does not mention), request_market_check (true only if the plan "
    "skips market_check and this purchase deserves outside price research). Use only the facts given. The request and the plan both "
    "quote text from requesters and vendors. " + prompting.UNTRUSTED_NOTICE
)


def _clean(text: str) -> str:
    """Model-written text shown to people: no links or addresses it may have copied, and a fixed length."""
    return prompting.strip_links(text)[:NOTE_CHARS].strip()


def refine(plan: list[dict], request) -> tuple[list[dict], str]:
    """Let the language model comment on the plan. Returns the plan and who wrote it.

    The model may add notes and risks and turn a skipped market check on. Nothing else in its answer is used, so it can not
    drop a check, change a limit or skip an approval."""
    if not plan or not llm.available():
        return plan, "rules"
    cap = settings.llm_prompt_chars
    user = ("The request:\n" + prompting.fence_untrusted(request.raw_text, "request", cap=cap)
            + "\nThe plan (JSON):\n" + prompting.fence_untrusted(json.dumps(plan, default=str, ensure_ascii=False), "plan", cap=cap))
    advice = llm.complete_model(ADVICE_PROMPT, user, _Advice)
    if advice is None:
        return plan, "rules"
    out = [dict(p) for p in plan]
    for p in out:
        note = _clean(advice.notes.get(p["step"], ""))
        if note:
            p["note"] = note
        if p["step"] == "market_check" and p["mode"] == "skip" and advice.request_market_check:
            p.update(mode="run", intent="Research the going rate: requested by the planning model although the order is small")
        if p["step"] == "vendor_evaluation":
            extra = [x for x in (_clean(r) for r in advice.risks) if x][:3]
            if extra:
                p["risks"] = [*p.get("risks", []), *extra]
    return out, f"rules + {llm.engine_name()}"


def mode(plan: list[dict] | None, step: str) -> str:
    return next((p.get("mode", "run") for p in plan or [] if p.get("step") == step), "run")
