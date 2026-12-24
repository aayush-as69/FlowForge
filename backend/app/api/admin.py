"""Policies, vendors, integrations, audit, dashboard and function catalogue."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api import serializers as ser
from app.core.db import get_db, utcnow
from app.core.security import require
from app.core.config import settings
from app.integrations import crustdata, olostep
from app.integrations.adapters import check_health, email_is_live
from app.models import AuditEvent, BusinessFunction, Integration, Policy, Vendor, Workflow
from app.schemas.api import IntegrationUpdate, PolicyUpdate, SimulateIn, VendorUpdate
from app.services import audit, dashboard, policy_engine, policy_simulator, runner
from app.workflows import sourcing

policies_router = APIRouter(prefix="/policies", tags=["policies"])
vendors_router = APIRouter(prefix="/vendors", tags=["vendors"])
integrations_router = APIRouter(prefix="/integrations", tags=["integrations"])
audit_router = APIRouter(prefix="/audit", tags=["audit"])
dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
functions_info_router = APIRouter(prefix="/functions", tags=["functions"])


def ser_policy(p: Policy) -> dict:
    return {"id": p.id, "key": p.key, "name": p.name, "category": p.category, "rule_type": p.rule_type, "params": p.params,
            "severity": p.severity, "enabled": p.enabled, "description": p.description, "version": p.version,
            "updated_by": p.updated_by, "updated_at": p.updated_at, "function_key": p.function_key}


@policies_router.get("")
def list_policies(db: Session = Depends(get_db), user=Depends(require("policies:read"))):
    return [ser_policy(p) for p in db.query(Policy).filter(Policy.org_id == user.org_id).order_by(Policy.id)]


@policies_router.post("/simulate")
def simulate_policies(body: SimulateIn, db: Session = Depends(get_db), user=Depends(require("policies:write"))):
    """Dry run: nothing is saved. Replays history (or one hypothetical purchase) under the proposed policy edits."""
    changes = [c.model_dump(exclude_unset=True) for c in body.changes]
    try:
        if body.purchase is not None:
            return {"mode": "purchase", **policy_simulator.simulate_one(db, user.org_id, body.purchase.model_dump(), changes)}
        return {"mode": "history", **policy_simulator.simulate(db, user.org_id, changes, body.sample)}
    except policy_simulator.SimulationError as err:
        raise HTTPException(422, str(err)) from err


@policies_router.patch("/{pid}")
def update_policy(pid: int, body: PolicyUpdate, db: Session = Depends(get_db), user=Depends(require("policies:write"))):
    p = db.get(Policy, pid)
    if p is None or p.org_id != user.org_id:
        raise HTTPException(404, "Policy not found.")
    before = ser_policy(p)
    if body.params is not None:
        err = policy_engine.validate_params(p.rule_type, body.params)
        if err:
            raise HTTPException(422, err)
        p.params = body.params
    if body.enabled is not None:
        p.enabled = body.enabled
    if body.severity is not None:
        p.severity = body.severity
    p.version += 1
    p.updated_by = user.name
    p.updated_at = utcnow()
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="policy.updated",
                 input={"policy": p.key, "before": {"params": before["params"], "enabled": before["enabled"], "severity": before["severity"]}},
                 output={"params": p.params, "enabled": p.enabled, "severity": p.severity, "version": p.version},
                 reason="Policy changed by administrator", status="applied")
    db.commit()
    return ser_policy(p)


def ser_vendor(v: Vendor) -> dict:
    return {"id": v.id, "name": v.name, "approved": v.approved, "available": v.available, "categories": v.categories,
            "catalog": v.catalog, "historical_avg": v.historical_avg, "rating": v.rating, "warranty_years": v.warranty_years,
            "delivery_days": v.delivery_days, "reliability_score": v.reliability_score, "compliance_score": v.compliance_score,
            "contact_email": v.contact_email, "notes": v.notes}


@vendors_router.get("")
def list_vendors(db: Session = Depends(get_db), user=Depends(require("vendors:read"))):
    return [ser_vendor(v) for v in db.query(Vendor).filter(Vendor.org_id == user.org_id).order_by(Vendor.id)]


@vendors_router.patch("/{vid}")
def update_vendor(vid: int, body: VendorUpdate, db: Session = Depends(get_db), user=Depends(require("vendors:write"))):
    v = db.get(Vendor, vid)
    if v is None or v.org_id != user.org_id:
        raise HTTPException(404, "Vendor not found.")
    changes = body.model_dump(exclude_unset=True)
    for k, val in changes.items():
        setattr(v, k, val)
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="vendor.updated",
                 input={"vendor": v.name}, output=changes, status="applied")
    db.commit()
    return ser_vendor(v)


def ser_integration(i: Integration) -> dict:
    live = (i.key == "email" and email_is_live()) or (i.key == "market_intel" and olostep.configured()) or (i.key == "people_data" and crustdata.configured())
    email_provider = "Resend (HTTPS email API)" if settings.resend_api_key else f"SMTP ({settings.smtp_host})"
    provider = (email_provider if i.key == "email" and live else "Olostep (live web research)" if i.key == "market_intel" and live
                else "Crustdata (live company and people data)" if i.key == "people_data" and live else i.provider)
    return {"id": i.id, "key": i.key, "name": i.name, "description": i.description,
            "provider": provider, "mode": "live" if live else i.mode,
            "status": i.status, "latency_ms": i.latency_ms, "last_checked_at": i.last_checked_at, "capabilities": i.capabilities,
            "calls_total": i.calls_total, "failures_total": i.failures_total}


@integrations_router.get("")
def list_integrations(db: Session = Depends(get_db), user=Depends(require("integrations:read"))):
    return [ser_integration(i) for i in db.query(Integration).filter(Integration.org_id == user.org_id).order_by(Integration.id)]


def _own_integration(db: Session, user, key: str) -> Integration | None:
    return db.query(Integration).filter(Integration.key == key, Integration.org_id == user.org_id).first()


@integrations_router.post("/{key}/check")
def check(key: str, db: Session = Depends(get_db), user=Depends(require("integrations:manage"))):
    row = _own_integration(db, user, key)
    if row is None:
        raise HTTPException(404, "Integration not found.")
    check_health(db, row)
    db.commit()
    return ser_integration(row)


@integrations_router.patch("/{key}")
def update_integration(key: str, body: IntegrationUpdate, db: Session = Depends(get_db), user=Depends(require("integrations:manage"))):
    row = _own_integration(db, user, key)
    if row is None:
        raise HTTPException(404, "Integration not found.")
    row.status = body.status
    check_health(db, row)
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="integration.updated",
                 input={"integration": key}, output={"status": row.status}, status="applied")
    db.commit()
    return ser_integration(row)


@audit_router.get("")
def list_audit(workflow_id: int | None = None, actor_type: str | None = None, q: str | None = None, include_steps: bool = False,
               page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
               db: Session = Depends(get_db), user=Depends(require("audit:read"))):
    query = db.query(AuditEvent).filter(AuditEvent.org_id == user.org_id)
    if workflow_id:
        query = query.filter(AuditEvent.workflow_id == workflow_id)
    if actor_type:
        query = query.filter(AuditEvent.actor_type == actor_type)
    if not include_steps:
        query = query.filter(AuditEvent.action.notlike("step.%"))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(AuditEvent.action.ilike(like), AuditEvent.actor.ilike(like), AuditEvent.reason.ilike(like)))
    total = query.count()
    rows = query.order_by(AuditEvent.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ser.page([ser.ser_audit(e) for e in rows], total, page, page_size)


@audit_router.get("/verify")
def verify_audit(db: Session = Depends(get_db), user=Depends(require("audit:read"))):
    return audit.verify_chain(db, user.org_id)


@dashboard_router.get("/summary")
def dashboard_summary(db: Session = Depends(get_db), user=Depends(require("dashboard:read"))):
    return dashboard.summary(db, user.org_id, user)


@dashboard_router.get("/observability")
def observability(db: Session = Depends(get_db), user=Depends(require("dashboard:read"))):
    return dashboard.observability(db, user.org_id, dashboard.api_stats(db, user.org_id))


@functions_info_router.get("")
def list_functions(db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    rows = db.query(BusinessFunction).filter(BusinessFunction.org_id == user.org_id).order_by(BusinessFunction.sort_order).all()
    counts: dict[str, dict[str, int]] = {}
    for key, status, n in (db.query(Workflow.function_key, Workflow.status, func.count())
                           .filter(Workflow.org_id == user.org_id).group_by(Workflow.function_key, Workflow.status)):
        counts.setdefault(key, {})[status] = n
    out = []
    for f in rows:
        by_status = counts.get(f.key, {})
        out.append({"key": f.key, "name": f.name, "description": f.description, "status": f.status, "outcome": f.outcome,
                    "stats": {"total": sum(by_status.values()),
                              "active": sum(by_status.get(x, 0) for x in ("pending", "running", "waiting_human", "waiting_external")),
                              "completed": by_status.get("completed", 0)} if f.status == "active" else None})
    return out


@functions_info_router.get("/{key}")
def get_function(key: str, db: Session = Depends(get_db), user=Depends(require("workflows:read"))):
    """One business function. Data-defined functions also carry the published workflow that runs them."""
    from app.models import WorkflowDefinitionRecord

    f = db.query(BusinessFunction).filter(BusinessFunction.org_id == user.org_id, BusinessFunction.key == key).first()
    if f is None:
        raise HTTPException(404, "Unknown function.")
    d = (db.query(WorkflowDefinitionRecord)
         .filter(WorkflowDefinitionRecord.org_id == user.org_id, WorkflowDefinitionRecord.key == key,
                 WorkflowDefinitionRecord.status == "published")
         .order_by(WorkflowDefinitionRecord.version.desc()).first())
    recent_q = db.query(Workflow).filter(Workflow.org_id == user.org_id, Workflow.function_key == key)
    if user.role == "requester":  # requesters may only open their own workflows, so list only those
        recent_q = recent_q.filter(Workflow.id.in_(dashboard.own_workflow_ids(user)))
    recent = recent_q.order_by(Workflow.id.desc()).limit(10).all()
    definition = None
    if key == sourcing.FUNCTION_KEY:  # built in code, so it is not in the builder's table
        definition = {"run_path": "/functions/sourcing/run", "example": sourcing.EXAMPLE,
                      "steps": [{"name": s.name, "type": "crustdata" if s.allowed_tools else "extract"} for s in sourcing.DEFINITION.steps]}
    elif d:
        definition = {"id": d.id, "version": d.version, "run_path": f"/builder/definitions/{d.id}/run",
                      "steps": [{"name": s["name"], "type": s["type"]} for s in d.spec["steps"]]}
    return {"key": f.key, "name": f.name, "description": f.description, "status": f.status, "outcome": f.outcome,
            "definition": definition,
            "recent": [{"id": w.id, "title": w.title, "status": w.status, "outcome": w.outcome} for w in recent]}


class SourcingRunIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@functions_info_router.post("/sourcing/run", status_code=201)
def run_sourcing(body: SourcingRunIn, bg: BackgroundTasks, db: Session = Depends(get_db),
                 user=Depends(require("workflows:operate"))):
    try:
        wf = sourcing.start(db, user, body.text)
    except sourcing.QueryError as e:
        raise HTTPException(422, str(e))
    audit.record(db, org_id=user.org_id, workflow_id=wf.id, actor_type="user", actor=user.name,
                 action="workflow.submitted", input={"definition": sourcing.DEFINITION_KEY}, status="submitted")
    db.commit()
    bg.add_task(runner.submit, wf.id)
    return ser.ser_workflow(wf)
