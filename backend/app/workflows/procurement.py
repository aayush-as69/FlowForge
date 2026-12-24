"""Procurement: the first business function implemented on the reusable workflow engine.

Nothing here is engine logic — it only declares steps, handlers and exception specs. A future function
(finance ops, onboarding, collections…) defines its own WorkflowDefinition and reuses every engine."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents import explain, planner
from app.agents.planner import build_plan
from app.core.config import settings
from app.core.db import utcnow
from app.decisions.engine import DecisionConfig, decide
from app.exceptions.engine import ExceptionSpec, ResolverResult, register as register_exception
from app.integrations.email_templates import compose
from app.integrations import native
from app.models import Decision, Organization, Policy, PurchaseOrder, Vendor, WorkflowException
from app.services import fulfilment, market_benchmark, policy_engine, vendor_scoring
from app.services.policy_engine import inr
from app.workflows import registry
from app.workflows.types import ApprovalSpec, FlowException, StepContext, StepDef, StepResult, WorkflowDefinition

AGENT_SCOPES = frozenset({
    "documents:write", "crm:read", "hr:read", "vendors:read",
    "accounting:read", "accounting:write", "erp:write", "email:send", "market:read",
})  # deliberately excludes payments:release

NON_RULE_CATEGORIES = {"decision", "exception"}


# ---------------------------------------------------------------- helpers
def _policies(db: Session, org_id: int) -> list[Policy]:
    return db.query(Policy).filter(Policy.org_id == org_id, Policy.function_key == "procurement").order_by(Policy.id).all()


def _days_until(req) -> int | None:
    if not req.required_date:
        return None
    return max((req.required_date - utcnow().date()).days, 0)


def _facts(sctx: StepContext, **extra) -> dict:
    r = sctx.request
    base = {"category": r.category, "quantity": r.quantity, "budget": r.budget, "purpose": r.purpose,
            "required_date": r.required_date, "item": r.item}
    base.update(extra)
    return base


def _apply_policy_override(report: policy_engine.PolicyReport, overrides: dict) -> None:
    accepted = set(overrides.get("accepted_policy_blocks", []))
    if not accepted:
        return
    for res in report.results:
        if res.key in accepted and res.status == "fail" and res.severity == "block":
            res.status, res.severity = "warn", "warn"
            res.message += " — overridden by authorised human review"


def _po_for(sctx: StepContext) -> PurchaseOrder | None:
    return sctx.db.query(PurchaseOrder).filter(PurchaseOrder.workflow_id == sctx.workflow.id).first()


# ---------------------------------------------------------------- step handlers
def ingest(sctx: StepContext) -> StepResult:
    r = sctx.request
    doc = sctx.tool("documents.store", name=f"request-{r.id}.txt", content=r.raw_text)
    sctx.audit("request.received", actor_type="user", actor=r.requester.name,
               input={"source": r.source, "text": r.raw_text[:400]}, output={"request_id": r.id, "document": doc["ref"]},
               status="received")
    return StepResult(output={"request_id": r.id, "source": r.source, "document_ref": doc["ref"], "characters": len(r.raw_text)},
                      decision="Accepted for processing", reason=f"Request received via {r.source.replace('_', ' ')} and archived")


def understand(sctx: StepContext) -> StepResult:
    r = sctx.request
    missing = [f for f in ("category", "quantity", "budget") if not getattr(r, f)]
    if missing:
        raise FlowException("MISSING_INFORMATION", f"Request is missing: {', '.join(missing)}")
    stakeholder = sctx.tool("crm.get_stakeholder", name=r.requester_name or r.requester.name, email=r.requester.email)
    extracted = {"item": r.item, "category": r.category, "quantity": r.quantity, "purpose": r.purpose,
                 "required_date": r.required_date, "required_date_text": r.required_date_text, "budget": r.budget,
                 "requirements": r.requirements}
    sctx.audit("request.extracted", actor_type="ai", actor=f"Extraction Agent ({r.extraction_engine})",
               input={"text": r.raw_text[:300]}, output=extracted, reason=f"Confidence {int(r.confidence * 100)}%"
               + (" — corrected by a human before execution" if r.corrected else ""), status="understood")
    plan, planned_by = planner.refine(sctx.workflow.plan, r)
    sctx.workflow.plan = plan
    sctx.set(stakeholder=stakeholder, planned_by=planned_by)
    sctx.audit("plan.prepared", actor_type="ai", actor=f"Planner ({planned_by})",
               output={"skips": [p["step"] for p in plan if p.get("mode") == "skip"], "risks": next((p["risks"] for p in plan if p.get("risks")), [])},
               status="planned")
    return StepResult(
        output={"extracted": extracted, "stakeholder": stakeholder, "confidence": r.confidence,
                "engine": r.extraction_engine, "human_corrected": r.corrected, "notes": r.extraction_notes,
                "plan": sctx.workflow.plan},
        decision=f"Understood as {r.quantity}× {r.category}", reason=f"Extraction confidence {int(r.confidence * 100)}% via {r.extraction_engine}")


def policy_check(sctx: StepContext) -> StepResult:
    r = sctx.request
    hr_verified = None
    if planner.needs_hr_check(r.purpose):
        hr = sctx.tool("hr.verify_new_hire", requester=r.requester.name, purpose=r.purpose)
        hr_verified = hr["verified"]
    facts = _facts(sctx, hr_verified=hr_verified)
    report = policy_engine.evaluate(facts, _policies(sctx.db, sctx.workflow.org_id))
    _apply_policy_override(report, sctx.overrides)
    sctx.audit("policy.evaluated", actor="Policy Engine", input=facts, output=report.to_dict(),
               result="pass" if report.passed else "fail", status="validated")
    sctx.set(policy_report=report.to_dict())
    if not report.passed:
        raise FlowException("POLICY_BLOCK", "Policy violation: " + "; ".join(x.message for x in report.blocking),
                            {"results": report.to_dict()["results"], "budget": r.budget})
    warns = len(report.warnings)
    return StepResult(output=report.to_dict(), decision="Policies satisfied" if not warns else f"Policies satisfied with {warns} flag(s)",
                      reason="; ".join(x.message for x in report.approvals_required) or "No approvals mandated at request stage")


def _vendor_input(sctx: StepContext) -> dict:
    r = sctx.request
    return {"category": r.category, "quantity": r.quantity, "budget": r.budget, "days_until_required": _days_until(r),
            "overrides": sctx.overrides, "excluded_vendor_ids": sctx.ctx.get("excluded_vendor_ids", [])}


def vendor_evaluation(sctx: StepContext) -> StepResult:
    r = sctx.request
    ctx, ov = sctx.ctx, sctx.overrides
    vendors = sctx.tool("vendors.search", category=r.category)
    weights = next((p.params.get("weights") for p in _policies(sctx.db, sctx.workflow.org_id)
                    if p.rule_type == "vendor_scoring" and p.enabled), None)
    days = _days_until(r)
    offers = vendor_scoring.evaluate_vendors(
        vendors, category=r.category, quantity=r.quantity, budget=r.budget, days_until_required=days, weights=weights,
        excluded_ids=set(ctx.get("excluded_vendor_ids", [])), relax=bool(ov.get("relax_constraints")))
    eligible = [o for o in offers if o["eligible"]]
    if not eligible:
        sctx.set(offers=offers)
        raise FlowException("NO_ELIGIBLE_VENDOR", "No approved vendor can meet the budget and delivery requirements",
                            {"offers": offers, "days": days, "budget": r.budget})
    forced = ov.get("forced_vendor_id")
    if forced is None:
        selected = eligible[0]
    else:
        selected = next((o for o in eligible if o["vendor_id"] == forced), None)
        if selected is None:
            # A reviewer chose this vendor. Never quietly substitute another one: surface it and ask a human.
            chosen = next((o for o in offers if o["vendor_id"] == forced), None)
            why = "; ".join(chosen["reasons"]) if chosen and chosen["reasons"] else "it is not among the evaluated vendors"
            name = chosen["name"] if chosen else f"vendor #{forced}"
            raise FlowException("FORCED_VENDOR_INELIGIBLE", f"The vendor chosen by a reviewer ({name}) is not eligible: {why}",
                                {"vendor_id": forced, "vendor": name, "offers": offers, "days": days, "budget": r.budget})
    recommendation = explain.vendor_recommendation(offers, selected, days)
    cfg = DecisionConfig.from_policies(_policies(sctx.db, sctx.workflow.org_id))
    sctx.set(offers=offers, selected=selected, recommendation=recommendation)
    sctx.audit("vendors.evaluated", actor_type="ai", actor="Vendor Evaluation Agent",
               input={"category": r.category, "quantity": r.quantity, "days_until_required": days},
               output={"selected": selected["name"], "ranking": [(o["name"], o["score"]) for o in eligible]},
               reason=recommendation, status="recommended")
    delta = selected["price_delta_pct"]
    if delta is not None and delta > cfg.anomaly_pct and not ov.get("accept_price_anomaly"):
        raise FlowException("PRICE_ANOMALY", f"{selected['name']}'s price is {delta}% above its historical average",
                            {"vendor_id": selected["vendor_id"], "vendor": selected["name"], "unit_price": selected["unit_price"],
                             "quantity": r.quantity, "historical_avg": selected["historical_avg"], "delta": delta,
                             "threshold": cfg.anomaly_pct, "offers": offers, "days": days, "budget": r.budget})
    sctx.db.add(Decision(workflow_id=sctx.workflow.id, step_id=sctx.step.id, kind="vendor_selection", outcome=selected["name"],
                         reason=recommendation, rule_trace=[{"vendor": o["name"], "score": o["score"], "eligible": o["eligible"],
                                                              "reasons": o["reasons"]} for o in offers],
                         actor="Vendor Evaluation Agent", actor_type="ai"))
    return StepResult(
        output={"offers": offers, "selected": selected, "recommendation": recommendation, "days_until_required": days,
                "weights": weights or vendor_scoring.DEFAULT_WEIGHTS},
        decision=f"Recommended {selected['name']} at {inr(selected['total'])}", reason=recommendation)


def market_check(sctx: StepContext) -> StepResult:
    """Market Intelligence Agent: research the live market price and the vendor's public reputation (Olostep), then let
    deterministic code judge the evidence. Best effort: if research is unavailable the workflow carries on without it."""
    r, sel = sctx.request, sctx.ctx["selected"]
    cfg = DecisionConfig.from_policies(_policies(sctx.db, sctx.workflow.org_id))
    # The plan was made for the vendor that led at the time, so its reason to skip is checked again on the actual offer.
    if planner.mode(sctx.workflow.plan, "market_check") == "skip" and not planner.needs_market_check(sel["total"], sel["price_delta_pct"], cfg):
        reason = f"{inr(sel['total'])} is a small order and {sel['name']}'s price is in line with its own history"
        sctx.set(market={"status": "not_needed", "reason": reason, "flag": False})
        return StepResult(status="skipped", output={"status": "not_needed", "reason": reason}, decision="Not needed (planned)", reason=reason)
    try:
        price = sctx.tool("market.research_price", item=r.item or r.category, category=r.category)
        signals = sctx.tool("market.vendor_signals", vendor_name=sel["name"])
    except FlowException as fe:
        if fe.code not in ("INTEGRATION_TIMEOUT", "INTEGRATION_UNAVAILABLE"):
            raise
        sctx.set(market={"status": "unavailable", "reason": fe.message, "flag": False})
        return StepResult(status="skipped", output={"status": "unavailable", "reason": fe.message}, decision="Market research unavailable",
                          reason=f"Continuing without external evidence: {fe.message}")
    assessment = market_benchmark.assess(sel["unit_price"], price, signals, settings.market_tolerance_pct)
    market = {"status": "researched", "engine": price.get("delivery"), "price": price, "signals": signals, "assessment": assessment,
              "vendor_unit_price": sel["unit_price"], "flag": assessment["flag"], "reason": "; ".join(assessment["reasons"])}
    sctx.set(market=market)
    sctx.audit("market.benchmarked", actor_type="ai", actor="Market Intelligence Agent",
               input={"item": r.item or r.category, "vendor": sel["name"], "unit_price": sel["unit_price"]},
               output={"verdict": assessment["verdict"], "delta_pct": assessment["delta_pct"], "market_typical": price.get("typical"),
                       "sentiment": signals.get("sentiment"), "sources": (price.get("sources") or []) + (signals.get("sources") or [])},
               reason=market["reason"], status="flagged" if assessment["flag"] else "benchmarked")
    label = {"in_line": "Price in line with market", "above_market": "Price above market", "below_market": "Price below market",
             "unverified": "Market price unverified"}[assessment["verdict"]]
    return StepResult(output=market, decision=label, reason=market["reason"])


def _market_facts(ctx: dict) -> dict:
    m = ctx.get("market")
    if not (m and m.get("status") == "researched"):
        return {}
    return {"market_flag": bool(m.get("flag")), "market_reason": m.get("reason"), "market_live": m.get("engine") == "olostep"}


def decision_step(sctx: StepContext) -> StepResult:
    r, ctx, ov = sctx.request, sctx.ctx, sctx.overrides
    sel = ctx["selected"]
    policies = _policies(sctx.db, sctx.workflow.org_id)
    facts = _facts(sctx, hr_verified=None, total=sel["total"], vendor={"name": sel["name"], "approved": sel["approved"]},
                   vendors_compared=len([o for o in ctx.get("offers", []) if o["eligible"]]))
    # HR verification was settled in the policy step; carry its result forward
    hr = next((x for x in ctx.get("policy_report", {}).get("results", []) if x["key"] == "hr_new_hire"), None)
    if hr is not None:
        facts["hr_verified"] = hr["status"] == "pass"
    report = policy_engine.evaluate(facts, policies)
    _apply_policy_override(report, ov)
    cfg = DecisionConfig.from_policies(policies)
    result = decide({"amount": sel["total"], "budget": r.budget, "vendor_approved": sel["approved"],
                     "price_delta_pct": sel["price_delta_pct"], "anomaly_accepted": bool(ov.get("accept_price_anomaly")),
                     "vendor_id": sel["vendor_id"], "grant": ctx.get("grant"), **_market_facts(ctx)}, report, cfg)
    label = f"Level {result.level} — {result.outcome.replace('_', ' ')}"
    sctx.db.add(Decision(workflow_id=sctx.workflow.id, step_id=sctx.step.id, kind="autonomy", level=result.level,
                         outcome=result.outcome, reason="; ".join(result.reasons), rule_trace=result.trace,
                         actor="FlowForge Decision Engine"))
    sctx.audit("decision.made", actor="Decision Engine", input={"amount": sel["total"], "vendor": sel["name"]},
               output=result.to_dict(), reason="; ".join(result.reasons), status=result.outcome)
    sctx.set(decision=result.to_dict(), policy_report_final=report.to_dict())
    return StepResult(output={**result.to_dict(), "policy": report.to_dict()}, decision=label, reason="; ".join(result.reasons))


def approval_step(sctx: StepContext) -> StepResult:
    ctx, r = sctx.ctx, sctx.request
    d, sel = ctx["decision"], ctx["selected"]
    if d["level"] == 1:
        return StepResult(status="skipped", decision="Not required", reason="Level 1 — decision rules allow autonomous execution")
    if d["approval_covered"]:
        g = ctx["grant"]
        return StepResult(status="skipped", decision="Covered by existing approval",
                          reason=f"Approval already granted by {g['by']} ({g['role']}) covers {inr(sel['total'])}")
    level = d["level"]
    report = ctx.get("policy_report_final", {})
    spec = ApprovalSpec(
        title=f"{'Human decision' if level == 3 else 'Approval'} required: {r.quantity}× {r.item or r.category} — {inr(sel['total'])}",
        summary=(f"Procure {r.quantity}× {r.item or r.category} from {sel['name']} for {inr(sel['total'])} "
                 f"({r.purpose or 'purpose not stated'}; needed {r.required_date_text or r.required_date or 'unspecified'})."),
        reason=" ".join(d["reasons"]),
        recommendation=f"Approve. {ctx.get('recommendation', '')}" if sel["total"] <= (r.budget or 0) else
        f"Review carefully: order value {inr(sel['total'])} exceeds the budget of {inr(r.budget)}.",
        risk=("High — significant spend requiring accountable sign-off." if level == 3 else
              "Low — price within budget and vendor approved; approval is required by policy thresholds."),
        risk_level="high" if level == 3 else "low",
        supporting_data={"selected": sel, "offers": ctx.get("offers", []), "policy": report, "budget": r.budget,
                         "decision_trace": d["trace"], "market": ctx.get("market"), "vendor_options": [o for o in ctx.get("offers", []) if o["eligible"] and o["approved"]]},
        assigned_role=d["required_role"] or "approver", level=level)
    return StepResult(status="wait_human", approval=spec, output={"requested_role": spec.assigned_role, "level": level},
                      decision=f"Waiting for {spec.assigned_role}", reason=spec.reason)


def purchase_order(sctx: StepContext) -> StepResult:
    r, ctx = sctx.request, sctx.ctx
    sel = ctx["selected"]
    avail = sctx.tool("vendors.confirm_availability", vendor_id=sel["vendor_id"])
    if not avail["available"]:
        raise FlowException("VENDOR_UNAVAILABLE", f"{sel['name']} cannot fulfil the order ({avail['stock']})",
                            {"vendor_id": sel["vendor_id"], "vendor": sel["name"], "offers": ctx.get("offers", []),
                             "days": _days_until(r), "budget": r.budget})
    cost_center = (ctx.get("stakeholder") or {}).get("cost_center", "CC-GENERAL")
    po_number = f"PO-{utcnow().year}-{sctx.workflow.id:05d}"
    po = _po_for(sctx)
    if po is not None:
        po_number = po.po_number
    # Reserved before the order goes out: two runs can no longer both pass a check and then overspend together.
    budget = sctx.tool("accounting.reserve_commitment", po_number=po_number, amount=sel["total"], cost_center=cost_center)
    if po is None:
        po = PurchaseOrder(workflow_id=sctx.workflow.id, vendor_id=sel["vendor_id"], po_number=po_number,
                           item=r.item or r.category, quantity=r.quantity, unit_price=sel["unit_price"], total=sel["total"],
                           currency=r.currency, status="draft")
        sctx.db.add(po)
    po.vendor_id, po.unit_price, po.total = sel["vendor_id"], sel["unit_price"], sel["total"]
    po.accounting_ref, po.expected_delivery = budget["accounting_ref"], None
    doc = sctx.tool("documents.store", name=f"{po.po_number}.pdf", content=f"{po.po_number}|{po.item}|{po.quantity}|{po.total}")
    po.document_ref, po.status = doc["ref"], "issued"
    sctx.db.flush()
    vendor = sctx.db.get(Vendor, sel["vendor_id"])
    link = fulfilment.vendor_link(po)
    delivery = sctx.tool(
              "email.send", to=vendor.contact_email or f"orders@{sel['name'].lower().replace(' ', '')}.example",
              subject=f"Purchase order {po.po_number}: {po.quantity} × {po.item} ({inr(po.total)})",
              body=compose(greeting=f"Hello {sel['name']} team,",
                           intro="Please confirm that you can supply the items below, and by when.",
                           details=[("PO number", po.po_number), ("Item", po.item), ("Quantity", po.quantity),
                                    ("Unit price", inr(po.unit_price)), ("Total", inr(po.total))],
                           action=(f"Confirm or decline the order, and send your invoice, here: {link}" if link else
                                   "Reply to your usual contact to confirm the delivery date."),
                           org_name=_org_name(sctx)))
    sctx.set(po_number=po.po_number)
    return StepResult(output={"po_number": po.po_number, "vendor": sel["name"], "total": po.total, "document": doc["ref"],
                              "budget_reservation": budget, "email_delivery": delivery["delivery"]}, decision=f"Issued {po.po_number}",
                      reason=f"{inr(po.total)} reserved from {budget['cost_center']}, then the order was issued to {sel['name']}")


def _org_name(sctx: StepContext) -> str | None:
    org = sctx.db.get(Organization, sctx.workflow.org_id)
    return org.name if org else None


def erp_update(sctx: StepContext) -> StepResult:
    po = _po_for(sctx)
    r, ctx = sctx.request, sctx.ctx
    cost_center = (ctx.get("stakeholder") or {}).get("cost_center", "CC-GENERAL")
    erp = sctx.tool("erp.create_purchase_order", po={"po_number": po.po_number, "vendor_id": po.vendor_id, "total": po.total, "category": r.category})
    acc = sctx.tool("accounting.reserve_commitment", po_number=po.po_number, amount=po.total, cost_center=cost_center)
    po.erp_ref, po.accounting_ref = erp["erp_ref"], acc["accounting_ref"]
    return StepResult(output={"erp": erp, "accounting": acc}, decision="ERP and accounting updated",
                      reason=f"PO posted as {erp['erp_ref']}; commitment {acc['accounting_ref']}")


def _confirmation_ready(sctx: StepContext) -> bool:
    return fulfilment.confirmation(sctx.db, sctx.workflow, _po_for(sctx)) is not None


def fulfillment(sctx: StepContext) -> StepResult:
    po, r = _po_for(sctx), sctx.request
    conf = fulfilment.confirmation(sctx.db, sctx.workflow, po)
    if conf is None:
        return StepResult(status="wait_external", output={"waiting_for": ["vendor_confirmation"], "po_number": po.po_number},
                          decision=f"Waiting for {po.vendor.name}", reason=f"{po.vendor.name} has not confirmed {po.po_number} yet")
    if conf.status == "declined":
        po.status = "declined"
        raise FlowException("VENDOR_DECLINED", f"{po.vendor.name} declined {po.po_number}: {conf.note}",
                            {"vendor_id": po.vendor_id, "vendor": po.vendor.name, "answered_at": conf.created_at.isoformat(),
                             "offers": sctx.ctx.get("offers", []), "days": _days_until(r), "budget": r.budget})
    late = bool(r.required_date and conf.eta_date and conf.eta_date > r.required_date)
    accepted = {"vendor_id": po.vendor_id, "eta": str(conf.eta_date)}
    if late and not sctx.overrides.get("relax_constraints") and sctx.overrides.get("accepted_eta") != accepted:
        raise FlowException("DELIVERY_LATE", f"{po.vendor.name} can deliver on {conf.eta_date}, after the required date {r.required_date}", accepted)
    po.status = "confirmed"
    po.expected_delivery = conf.eta_date
    details = [("PO number", po.po_number), ("Item", po.item), ("Quantity", po.quantity), ("Total", inr(po.total)),
               ("Expected delivery", po.expected_delivery)]
    if conf.tracking:
        details.append(("Tracking", conf.tracking))
    sctx.tool("email.send", to=r.requester.email, subject=f"Order confirmed: {po.item} ({inr(po.total)}), delivery by {po.expected_delivery}",
              body=compose(greeting=f"Hello {r.requester.name},", intro=f"{po.vendor.name} has confirmed your order.", details=details,
                           action="When it arrives, open the request in FlowForge and record what you received.", org_name=_org_name(sctx)))
    return StepResult(output={"vendor_confirmation": {"reference": conf.confirmation, "tracking": conf.tracking, "eta_date": conf.eta_date,
                                                      "source": conf.source, "recorded_by": conf.recorded_by},
                              "expected_delivery": po.expected_delivery, "requester_notified": r.requester.email},
                      decision="Vendor confirmed the order", reason=f"Delivery expected {po.expected_delivery}; recorded by {conf.recorded_by}")


def _verification_inputs(sctx: StepContext):
    po, org = _po_for(sctx), sctx.workflow.org_id
    return fulfilment.receipt(sctx.db, org, po), fulfilment.invoice(sctx.db, org, po)


def _verification_ready(sctx: StepContext) -> bool:
    return all(_verification_inputs(sctx))


def verification(sctx: StepContext) -> StepResult:
    po, r, ctx, ov = _po_for(sctx), sctx.request, sctx.ctx, sctx.overrides
    receipt, invoice = _verification_inputs(sctx)
    waiting = [name for name, row in (("goods_receipt", receipt), ("vendor_invoice", invoice)) if row is None]
    if waiting:
        what = {"goods_receipt": "someone to record the delivery", "vendor_invoice": f"{po.vendor.name}'s invoice"}
        return StepResult(status="wait_external", output={"waiting_for": waiting, "po_number": po.po_number},
                          decision="Waiting for delivery" if receipt is None else "Waiting for the invoice",
                          reason="Waiting for " + " and ".join(what[w] for w in waiting))
    checks = []

    def check(name, ok, detail, hard=True):
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "hard": hard})

    check("ERP reference recorded", po.erp_ref, po.erp_ref or "missing")
    check("Accounting commitment recorded", po.accounting_ref, po.accounting_ref or "missing")
    grant = ctx.get("grant") or {}
    covered = bool(grant) and po.total <= grant["max_amount"] and grant.get("vendor_id") == po.vendor_id
    check("Spend within budget or explicitly approved", po.total <= (r.budget or 0) or covered,
          f"{inr(po.total)} vs budget {inr(r.budget)}")
    if r.required_date:
        # Already happened, so it is reported and not blocked on; a late date promised up front was reviewed at confirmation.
        check("Delivered by the required date", receipt.received_on <= r.required_date,
              f"received {receipt.received_on}, required {r.required_date}", hard=False)
    match = sctx.tool("accounting.match_invoice", po_number=po.po_number, ordered_quantity=po.quantity, unit_price=po.unit_price)
    fingerprint = f"{invoice.invoice_number}|{invoice.quantity}|{invoice.unit_price}|{invoice.total}|{receipt.quantity}|{receipt.condition_ok}"
    accepted = ov.get("accepted_mismatch") == fingerprint
    for line in match["lines"]:
        check(line["check"], line["ok"] or accepted, line["detail"] + (" (difference accepted by a reviewer)" if accepted and not line["ok"] else ""))
    failed = [c for c in checks if not c["ok"] and c["hard"]]
    if failed:
        raise FlowException("VERIFICATION_MISMATCH", "Verification failed: " + "; ".join(f"{c['check']} ({c['detail']})" for c in failed),
                            {"checks": checks, "fingerprint": fingerprint, "po_total": match["po_total"], "invoice_total": match["invoice_total"],
                             "received_quantity": receipt.quantity, "ordered_quantity": po.quantity})
    po.status = "fulfilled"
    return StepResult(output={"checks": checks, "invoice": match}, decision="Verified",
                      reason=f"{receipt.quantity} received (recorded by {receipt.recorded_by}); invoice {invoice.invoice_number} "
                      + ("accepted with a reviewed difference" if accepted else "matches the order"))


def complete(sctx: StepContext) -> StepResult:
    wf, r, db = sctx.workflow, sctx.request, sctx.db
    po = _po_for(sctx)
    excs = db.query(WorkflowException).filter(WorkflowException.workflow_id == wf.id).all()
    from app.models import Approval

    humans = db.query(Approval).filter(Approval.workflow_id == wf.id, Approval.status.in_(["approved", "modified"])).count()
    auto = len([e for e in excs if e.status in ("auto_resolved", "retrying", "resolving")])
    receipt, invoice = _verification_inputs(sctx)
    outcome = explain.final_outcome(
        {"po_number": po.po_number, "quantity": po.quantity, "item": po.item, "total": po.total, "erp_ref": po.erp_ref,
         "accounting_ref": po.accounting_ref, "received": receipt, "invoice": invoice}, po.vendor.name, humans, len(excs), auto)
    wf.outcome = outcome
    wf.outcome_data = {"po_number": po.po_number, "vendor": po.vendor.name, "total": po.total, "erp_ref": po.erp_ref,
                       "accounting_ref": po.accounting_ref, "expected_delivery": str(po.expected_delivery),
                       "received_on": str(receipt.received_on), "received_quantity": receipt.quantity, "invoice_number": invoice.invoice_number,
                       "invoice_total": invoice.total,
                       "human_decisions": humans, "exceptions": len(excs), "auto_resolved": auto}
    r.status = "closed"
    sctx.tool("email.send", to=r.requester.email, subject=f"Procurement complete: {po.po_number} ({inr(po.total)})",
              body=compose(greeting=f"Hello {r.requester.name},", intro=outcome,
                           details=[("PO number", po.po_number), ("Vendor", po.vendor.name), ("Total", inr(po.total)),
                                    ("Received", receipt.received_on), ("Invoice", invoice.invoice_number)],
                           org_name=_org_name(sctx)))
    return StepResult(output=wf.outcome_data, decision="Procurement complete", reason=outcome)


def on_cancel(db: Session, wf) -> None:
    """Free the budget of an order that will not go ahead. Once goods or an invoice exist the money is owed, so it stays booked."""
    po = db.query(PurchaseOrder).filter(PurchaseOrder.workflow_id == wf.id).first()
    number = po.po_number if po is not None else f"PO-{utcnow().year}-{wf.id:05d}"
    if po is not None:
        if fulfilment.receipt(db, wf.org_id, po) or fulfilment.invoice(db, wf.org_id, po):
            return
        po.status = "cancelled"
        native.cancel_purchase_order(db, wf.org_id, number)
    native.release_commitment(db, wf.org_id, number)


def completion_criteria(db: Session, wf) -> list[str]:
    unmet = []
    po = db.query(PurchaseOrder).filter(PurchaseOrder.workflow_id == wf.id).first()
    if po is None:
        return ["no purchase order exists"]
    if not po.erp_ref:
        unmet.append("ERP reference missing")
    if not po.accounting_ref:
        unmet.append("accounting commitment missing")
    open_exc = db.query(WorkflowException).filter(
        WorkflowException.workflow_id == wf.id,
        WorkflowException.status.in_(["open", "awaiting_review", "escalated", "failed", "retrying", "resolving"])).count()
    # statuses retrying/resolving are closed out when their step completes, so any left over are unresolved
    if open_exc:
        unmet.append(f"{open_exc} unresolved exception(s)")
    return unmet


# ---------------------------------------------------------------- exception specs
def alternative_vendor_resolver(sctx: StepContext, fe: FlowException) -> ResolverResult:
    """Search approved alternatives → recalculate price → (engine) re-run policy check and decision."""
    ctx, ov = sctx.ctx, sctx.overrides
    d = fe.details
    cfg = DecisionConfig.from_policies(_policies(sctx.db, sctx.workflow.org_id))
    current = d.get("vendor_id")
    excluded = set(ctx.get("excluded_vendor_ids", []))
    if fe.code in ("VENDOR_UNAVAILABLE", "VENDOR_DECLINED"):
        excluded.add(current)
    rejected, candidates = [], []
    for o in d.get("offers") or ctx.get("offers", []):
        if o["vendor_id"] == current:
            continue
        why = list(o["reasons"])
        if o["vendor_id"] in excluded and "Currently unavailable" not in why:
            why.append("Currently unavailable")
        if o["price_delta_pct"] is not None and o["price_delta_pct"] > cfg.anomaly_pct:
            why.append(f"price is {o['price_delta_pct']}% above its historical average")
        if fe.code == "PRICE_ANOMALY" and o["reliability"] < cfg.min_alt_reliability:
            why.append(f"reliability {o['reliability']:g}% is below the required {cfg.min_alt_reliability:g}%")
        (rejected if why else candidates).append({"vendor": o["name"], "why": why, "offer": o} if why else o)
    fe.details = {**fe.details, "alternatives_rejected": [{"vendor": r["vendor"], "why": r["why"]} for r in rejected]}
    if not candidates:
        names = "; ".join(f"{r['vendor']}: {', '.join(r['why'])}" for r in rejected) or "no other approved vendors"
        return ResolverResult(False, f"Searched approved alternatives — none safe to substitute ({names})")
    best = max(candidates, key=lambda o: o["score"])
    return ResolverResult(
        True, f"Approved alternative {best['name']} found at {inr(best['total'])}; recalculating price, re-running policy checks and decision",
        # The substitute was never approved by a person, so any earlier approval no longer applies.
        patch={"overrides": {**ov, "forced_vendor_id": best["vendor_id"]}, "excluded_vendor_ids": sorted(excluded), "grant": None},
        rewind_to="vendor_evaluation", data={"alternative": best["name"]})


def _anomaly_review(sctx: StepContext, fe: FlowException, trace: list[dict]) -> ApprovalSpec:
    d = fe.details
    r = sctx.request
    text = explain.anomaly_review(d, d.get("alternatives_rejected", []), r.budget, d.get("days"))
    rationale = explain.ai_rationale({"summary": text["summary"], "reason": text["reason"], "budget": r.budget})
    eligible = [o for o in d["offers"] if o["eligible"] and o["approved"]]
    return ApprovalSpec(
        title=f"Price anomaly: {d['vendor']} is {d['delta']}% above historical average", summary=text["summary"],
        reason=text["reason"], recommendation=text["recommendation"], risk=text["risk"], risk_level="medium",
        supporting_data={"offers": d["offers"], "vendor_options": eligible, "trace": trace, "ai_rationale": rationale,
                         "alternatives_rejected": d.get("alternatives_rejected", []), "budget": r.budget,
                         "price": {"unit": d["unit_price"], "historical": d["historical_avg"], "delta_pct": d["delta"]}},
        assigned_role="approver", level=2, kind="exception_review")


def _no_vendor_review(sctx, fe, trace) -> ApprovalSpec:
    d = fe.details
    why = "; ".join(f"{o['name']}: {', '.join(o['reasons'])}" for o in d["offers"])
    return ApprovalSpec(
        title="No eligible vendor meets the requirements", summary=fe.message,
        reason=f"Every vendor was excluded — {why}.",
        recommendation="Approve to relax delivery/budget constraints and take the best approved vendor, or Reject to stop and re-scope the request.",
        risk="Medium — the order may arrive after the required date or exceed budget.", risk_level="medium",
        supporting_data={"offers": d["offers"], "trace": trace, "vendor_options": [o for o in d["offers"] if o["approved"]]},
        assigned_role="manager", level=2, kind="exception_review", options=["approve", "reject", "escalate"])


def _policy_review(sctx, fe, trace) -> ApprovalSpec:
    return ApprovalSpec(
        title=f"Policy violation: {sctx.workflow.title}", summary=fe.message,
        reason="A blocking policy failed. Only an accountable administrator can authorise an exception to policy.",
        recommendation="Reject unless there is a documented business justification; policy exceptions are audited.",
        risk="High — proceeding bypasses an organisational control.", risk_level="high",
        supporting_data={"policy": fe.details.get("results", []), "trace": trace},
        assigned_role="admin", level=3, kind="exception_review", options=["approve", "reject"])


def _mismatch_review(sctx, fe, trace) -> ApprovalSpec:
    d = fe.details
    failed = "; ".join(f"{c['check']}: {c['detail']}" for c in d["checks"] if not c["ok"] and c["hard"])
    diff = d["invoice_total"] - d["po_total"]
    return ApprovalSpec(
        title=f"Delivery or invoice does not match: {sctx.workflow.title}", summary=fe.message, reason=failed,
        recommendation="Ask the vendor for a corrected invoice, or correct the delivery record: either one withdraws this review and the match runs "
        "again. Approve only to accept the difference as it is. Reject to stop the workflow and settle it outside FlowForge.",
        risk=f"The invoice is {inr(abs(diff))} {'above' if diff > 0 else 'below'} the order." if diff else "The totals agree, but the goods do not match the order.",
        risk_level="high" if diff > 0 else "medium", supporting_data={"checks": d["checks"], "trace": trace},
        assigned_role="manager", level=2, kind="exception_review", options=["approve", "reject", "escalate"])


def _late_review(sctx, fe, trace) -> ApprovalSpec:
    return ApprovalSpec(
        title=f"Late delivery: {sctx.workflow.title}", summary=fe.message, reason="The vendor's promised date misses the date the requester asked for.",
        recommendation="Approve if the requester can wait, or Reject to stop the order.",
        risk="Medium: the goods arrive after they are needed.", risk_level="medium", supporting_data={"details": fe.details, "trace": trace},
        assigned_role="approver", level=2, kind="exception_review", options=["approve", "reject", "escalate"])


def _validate_vendor_swap(details: dict, modification: dict) -> str | None:
    """A reviewer may only swap in a vendor the engine evaluated and considers approved and eligible."""
    vendor_id = modification.get("vendor_id")
    offer = next((o for o in details.get("offers") or [] if o["vendor_id"] == vendor_id), None)
    if offer is None:
        return "The chosen vendor was not evaluated for this request."
    if not offer["approved"]:
        return f"{offer['name']} is not an approved vendor."
    if not offer["eligible"]:
        return f"{offer['name']} is not eligible for this request ({'; '.join(offer['reasons']) or 'constraints not met'})."
    return None


def _validate_unavailable_swap(details: dict, modification: dict) -> str | None:
    if modification.get("vendor_id") == details.get("vendor_id"):
        return f"{details.get('vendor', 'That vendor')} is the vendor that is unavailable; choose a different one."
    return _validate_vendor_swap(details, modification)


register_exception(ExceptionSpec(
    "PRICE_ANOMALY", "vendor", "Vendor price anomaly", severity="medium", resolvers=[alternative_vendor_resolver],
    review_builder=_anomaly_review, review_role="approver",
    on_approve=lambda d: {"accept_price_anomaly": True, "forced_vendor_id": d["vendor_id"]},
    on_modify=lambda d, m: {"forced_vendor_id": int(m["vendor_id"]), "accept_price_anomaly": True},
    validate_modify=_validate_vendor_swap))
register_exception(ExceptionSpec(
    "VENDOR_UNAVAILABLE", "vendor", "Vendor unavailable", severity="medium", resolvers=[alternative_vendor_resolver],
    review_role="manager", on_approve=lambda d: {}, on_modify=lambda d, m: {"forced_vendor_id": int(m["vendor_id"])},
    validate_modify=_validate_unavailable_swap))
register_exception(ExceptionSpec(
    # Approving acknowledges the problem and lets the engine rank vendors normally again (price-anomaly rules still apply).
    "FORCED_VENDOR_INELIGIBLE", "vendor", "Chosen vendor is no longer eligible", severity="medium", review_role="approver",
    on_approve=lambda d: {"forced_vendor_id": None, "accept_price_anomaly": False}))
register_exception(ExceptionSpec(
    "NO_ELIGIBLE_VENDOR", "vendor", "No eligible vendor", severity="high", review_builder=_no_vendor_review,
    review_role="manager", on_approve=lambda d: {"relax_constraints": True}))
def _approve_policy_block(details: dict) -> dict:
    # A human may override only the specific blocking rules that were presented for review.
    # Never grant a blanket policy bypass or an artificial unlimited spend ceiling.
    accepted = [r["key"] for r in details.get("results", []) if r.get("status") == "fail" and r.get("severity") == "block"]
    return {"accepted_policy_blocks": accepted}


register_exception(ExceptionSpec(
    "POLICY_BLOCK", "policy", "Policy violation", severity="high", review_builder=_policy_review, review_role="admin",
    on_approve=_approve_policy_block))
register_exception(ExceptionSpec(
    "BUDGET_UNAVAILABLE", "policy", "Cost-centre budget unavailable", severity="high", review_role="manager",
    on_approve=lambda d: {}))
register_exception(ExceptionSpec(
    "VERIFICATION_MISMATCH", "verification", "Delivery or invoice does not match the order", severity="high", review_builder=_mismatch_review,
    review_role="manager", on_approve=lambda d: {"accepted_mismatch": d["fingerprint"]}))
register_exception(ExceptionSpec(
    # Approving means the vendor has been spoken to: their refusal is set aside and they are asked to answer again.
    "VENDOR_DECLINED", "vendor", "Vendor declined the order", severity="medium", resolvers=[alternative_vendor_resolver],
    review_role="manager", on_approve=lambda d: {"reopened_decline": d["answered_at"]}))
register_exception(ExceptionSpec(
    "DELIVERY_LATE", "vendor", "Vendor cannot meet the required date", severity="medium", review_builder=_late_review, review_role="approver",
    on_approve=lambda d: {"accepted_eta": {"vendor_id": d["vendor_id"], "eta": d["eta"]}}))
register_exception(ExceptionSpec(
    "MISSING_INFORMATION", "data", "Missing information", severity="low", recoverable=False, human_review=False))


# ---------------------------------------------------------------- definition
DEFINITION = registry.register(WorkflowDefinition(
    key="procurement.standard", function_key="procurement", name="Procurement", agent_scopes=AGENT_SCOPES,
    completion_criteria=completion_criteria, plan_fn=build_plan, on_cancel=on_cancel,
    steps=[
        StepDef("ingest", "Request", ingest, action="Register the request and archive the original input",
                allowed_tools=("documents.store",)),
        StepDef("understand", "Understand", understand, action="Validate AI-extracted data and enrich from CRM",
                allowed_tools=("crm.get_stakeholder",)),
        StepDef("policy_check", "Policy Check", policy_check, kind="decision",
                action="Evaluate configured business policies", allowed_tools=("hr.verify_new_hire",)),
        StepDef("vendor_evaluation", "Vendor Evaluation", vendor_evaluation, kind="decision", input_fn=_vendor_input,
                action="Compare approved vendors and recommend one", allowed_tools=("vendors.search",)),
        StepDef("market_check", "Market Check", market_check, kind="decision",
                action="Research live market price and vendor reputation on the web",
                allowed_tools=("market.research_price", "market.vendor_signals")),
        StepDef("decision", "Decision", decision_step, kind="decision",
                action="Apply decision rules: auto-execute, review or human decision"),
        StepDef("approval", "Approval", approval_step, kind="approval", action="Human approval when decision rules require it"),
        StepDef("purchase_order", "Purchase Order", purchase_order, action="Confirm availability, reserve the budget, issue the PO",
                allowed_tools=("vendors.confirm_availability", "accounting.reserve_commitment", "documents.store", "email.send")),
        StepDef("erp_update", "ERP Update", erp_update, action="Post the PO to ERP and commit spend in accounting",
                allowed_tools=("erp.create_purchase_order", "accounting.reserve_commitment")),
        StepDef("fulfillment", "Fulfillment", fulfillment, action="Wait for the vendor to confirm a delivery date, then notify the requester",
                ready_fn=_confirmation_ready, allowed_tools=("email.send",)),
        StepDef("verification", "Verification", verification, action="Wait for the delivery and the invoice, then match both against the order",
                ready_fn=_verification_ready, allowed_tools=("accounting.match_invoice",)),
        StepDef("complete", "Complete", complete, action="Close the request and record the outcome",
                allowed_tools=("email.send",)),
    ]))
