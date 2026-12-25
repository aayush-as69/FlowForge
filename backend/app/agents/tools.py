"""Explicit tool/action definitions with permission boundaries.

The AI layer can only *request* actions that are registered here. Every call is checked against
(1) the tools allowed for the current workflow step, (2) the scopes granted to the function's agent, and
(3) a hard block on destructive tools unless a human explicitly approved them. Every call is audited.

On top of that, ``call_tool`` is the harness every tool runs under:

- **Kill switch.** A tool named in ``FF_DISABLED_TOOLS`` is refused (``TOOL_DISABLED``, sent to an administrator), replays included.
- **Repeated identical call breaker.** The same tool with the same arguments in the same step may execute at most
  ``FF_TOOL_MAX_IDENTICAL_CALLS`` times within one trace (one engine run); the next one raises ``TOOL_LOOP_DETECTED``.
  Replays of a stored result do not count, because they reach no system.
- **In-call retries, idempotent tools only.** A transient rate limit or provider 5xx is retried here with full-jitter
  exponential backoff. Timeouts are not: each one already cost the tool's whole timeout on the runner thread, so the
  exception engine owns them (``INTEGRATION_TIMEOUT`` retries the step). Once this layer has retried, the error carries
  ``auto_retry: False`` so the exception engine does not multiply the attempts with step retries of its own.
- **Unknown outcomes are never guessed.** A tool that is not safe to repeat is never retried; a timeout or 5xx from it
  raises ``TOOL_OUTCOME_UNKNOWN``, which waits for a person to reconcile the target system before anything runs again.
- **Timeouts.** The live clients enforce the socket timeout themselves (``OLOSTEP_TIMEOUT``, ``CRUSTDATA_TIMEOUT``,
  ``RESEND_TIMEOUT``, ``SMTP_TIMEOUT``). ``ToolDef.timeout_s`` is the budget for the whole tool call, which can make
  several requests: a call that runs past it is logged as ``tool.slow``, and a timeout error names the tool and its budget.
- **Bounded audit.** The audit trail keeps at most ``max_output_chars`` of a tool's output, marked when cut; the full
  output stays in ``ToolExecution.output``.
- **Traces.** Every call emits a ``tool.call`` event (status ok / replayed / retry / error / blocked); each attempt sent
  to an adapter adds to the trace's ``tool_calls`` counter, and each in-call retry to ``tool_retries``."""
from __future__ import annotations

import hashlib
import json
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from app.agents.prompting import truncate
from app.core import tracing
from app.core.config import settings
from app.integrations.adapters import IntegrationError, get_adapter
from app.integrations.errors import IntegrationServerError, IntegrationTimeout
from app.integrations.native import BudgetExceeded
from app.models import ToolExecution
from app.services.policy_engine import inr
from app.workflows.types import FlowException

RETRY_CAP_S = 10.0  # longest single in-call backoff: the runner thread sleeping here holds the workflow's lease
_sleep = time.sleep  # seam so tests can observe backoff without waiting


@dataclass
class ToolDef:
    name: str
    description: str
    scope: str
    integration: str
    handler: Callable[..., Any]
    destructive: bool = False
    replay: bool = True  # False for a reading that goes stale: a retry must ask again, not reuse the old answer
    timeout_s: float = 10.0  # budget for the whole call; the live clients enforce their own socket timeouts
    # True when repeating the call cannot do anything twice (a read, or a write the system of record deduplicates).
    # May be a function of the adapter when that depends on how it is configured. Only idempotent tools are retried.
    idempotent: bool | Callable[[Any], bool] = False
    max_output_chars: int = 4000  # cap on the output copied into the audit trail (FF_TOOL_AUDIT_OUTPUT_CHARS caps it too)

    def is_idempotent(self, adapter: Any) -> bool:
        return bool(self.idempotent(adapter)) if callable(self.idempotent) else self.idempotent


TOOLS: dict[str, ToolDef] = {}


def tool(name: str, description: str, scope: str, integration: str, destructive: bool = False, replay: bool = True, *,
         timeout_s: float = 10.0, idempotent: bool | Callable[[Any], bool] = False, max_output_chars: int = 4000):
    def deco(fn):
        TOOLS[name] = ToolDef(name, description, scope, integration, fn, destructive, replay, timeout_s, idempotent, max_output_chars)
        return fn

    return deco


def _email_idempotent(adapter) -> bool:
    """A simulated send changes nothing, and Resend deduplicates on the Idempotency-Key for 24 hours. Plain SMTP has no
    such key: a send repeated after a timeout can be delivered twice."""
    live = getattr(adapter, "live", None)
    if live is None:
        return False
    return not live or bool(getattr(adapter, "via_resend", False))


# Native systems answer from FlowForge's own database: 10s is generous. Their writes are upserts on a natural key
# (content-addressed document ref, PO number), so repeating one changes nothing even though the key is only echoed back.
@tool("documents.store", "Store a document in enterprise document storage", "documents:write", "documents",
      timeout_s=10, idempotent=True, max_output_chars=1000)
def _store(sctx, adapter, name, content, idempotency_key=None):
    return adapter.store(name, content, idempotency_key=idempotency_key)


@tool("crm.get_stakeholder", "Look up requester/department/cost centre", "crm:read", "crm", timeout_s=10, idempotent=True,
      max_output_chars=2000)
def _crm(sctx, adapter, name, email, idempotency_key=None):
    return adapter.get_stakeholder(name, email)


@tool("hr.verify_new_hire", "Verify an employee requirement in the HR system", "hr:read", "hr", timeout_s=10, idempotent=True,
      max_output_chars=2000)
def _hr(sctx, adapter, requester, purpose, idempotency_key=None):
    return adapter.verify_new_hire(requester, purpose)


@tool("vendors.search", "Search the vendor database for a category", "vendors:read", "vendor_db", timeout_s=10, idempotent=True)
def _vsearch(sctx, adapter, category, idempotency_key=None):
    return adapter.search(sctx.workflow.org_id, category)


@tool("vendors.confirm_availability", "Confirm vendor stock/availability", "vendors:read", "vendor_db", replay=False,
      timeout_s=10, idempotent=True, max_output_chars=1000)
def _vavail(sctx, adapter, vendor_id, idempotency_key=None):
    return adapter.confirm_availability(vendor_id, simulate_outage=sctx.consume_fault("vendor_unavailable"))


@tool("accounting.check_budget", "Check budget availability for a cost centre", "accounting:read", "accounting", replay=False,
      timeout_s=10, idempotent=True, max_output_chars=2000)
def _acc_budget(sctx, adapter, amount, cost_center, idempotency_key=None):
    return adapter.check_budget(amount, cost_center)


@tool("accounting.reserve_commitment", "Check the budget and book the commitment as one locked operation", "accounting:write", "accounting",
      replay=False, timeout_s=10, idempotent=True, max_output_chars=2000)
def _acc_commit(sctx, adapter, po_number, amount, cost_center=None, idempotency_key=None):
    try:
        return adapter.reserve_commitment(po_number, amount, cost_center=cost_center, idempotency_key=idempotency_key)
    except BudgetExceeded as exc:
        raise FlowException("BUDGET_UNAVAILABLE", f"Cost centre {exc.code} has {inr(exc.remaining)} left but this order needs {inr(exc.amount)}",
                            {"cost_center": exc.code, "amount": exc.amount, "remaining": exc.remaining}) from exc


@tool("accounting.match_invoice", "Three-way match: purchase order, goods receipt and vendor invoice", "accounting:read", "accounting",
      replay=False, timeout_s=10, idempotent=True)
def _acc_match(sctx, adapter, po_number, ordered_quantity, unit_price, idempotency_key=None):
    return adapter.match_invoice(po_number, ordered_quantity, unit_price)


@tool("erp.create_purchase_order", "Create a purchase order in the ERP", "erp:write", "erp", timeout_s=10, idempotent=True,
      max_output_chars=2000)
def _erp(sctx, adapter, po, idempotency_key=None):
    return adapter.create_purchase_order(po, simulate_timeout=sctx.consume_fault("erp_timeout"), idempotency_key=idempotency_key)


@tool("email.send", "Send a notification email", "email:send", "email", timeout_s=15, idempotent=_email_idempotent,
      max_output_chars=2000)
def _email(sctx, adapter, to, subject, body, idempotency_key=None):
    return adapter.send(to, subject, body, idempotency_key=idempotency_key)


# Olostep research is read-only (it spends provider credits but changes nothing). A price check is one answer plus up
# to three source scrapes, each bounded by OLOSTEP_TIMEOUT, hence the longer budget.
@tool("market.research_price", "Research the live market price of an item on the web (Olostep)", "market:read", "market_intel",
      timeout_s=90, idempotent=True)
def _market_price(sctx, adapter, item, category, idempotency_key=None):
    return adapter.research_price(sctx.workflow.org_id, item, category, idempotency_key=idempotency_key)


@tool("market.vendor_signals", "Research a vendor's public reputation and risk signals on the web (Olostep)", "market:read", "market_intel",
      timeout_s=45, idempotent=True)
def _market_vendor(sctx, adapter, vendor_name, idempotency_key=None):
    return adapter.vendor_signals(vendor_name, idempotency_key=idempotency_key)


# Crustdata calls spend credits, and a failed attempt is not in the ledger the daily budget is checked against, so they are
# not safe to repeat blindly. Their client already retries 429/5xx itself. A company search pages and enriches, hence 120s.
@tool("crustdata.find_companies", "Find companies by city, funding round and recency, with round size, headcount and founders' LinkedIn (Crustdata; credit-budgeted)",
      "people_data:read", "people_data", timeout_s=120, idempotent=False, max_output_chars=8000)
def _find_companies(sctx, adapter, idempotency_key=None, **args):
    return adapter.find_companies(sctx.workflow.org_id, idempotency_key=idempotency_key, **args)


@tool("crustdata.preview_contact_cost", "Worst-case credit cost of enriching people's contact details. Calls nothing and spends nothing",
      "people_data:read", "people_data", timeout_s=10, idempotent=True)
def _preview_contacts(sctx, adapter, idempotency_key=None, **args):
    return adapter.preview_contacts(sctx.workflow.org_id, idempotency_key=idempotency_key, **args)


@tool("crustdata.enrich_contacts", "Fetch work email / phone for chosen people (Crustdata). Needs approved_credits covering the previewed worst case",
      "people_data:contacts", "people_data", timeout_s=60, idempotent=False, max_output_chars=8000)
def _enrich_contacts(sctx, adapter, idempotency_key=None, **args):
    return adapter.enrich_contacts(sctx.workflow.org_id, idempotency_key=idempotency_key, **args)


@tool("crustdata.rank_by_hiring", "Rank companies by recent job-posting activity (counts only, credit-budgeted; Crustdata)",
      "people_data:read", "people_data", timeout_s=60, idempotent=False, max_output_chars=8000)
def _rank_by_hiring(sctx, adapter, idempotency_key=None, **args):
    return adapter.rank_by_hiring(sctx.workflow.org_id, idempotency_key=idempotency_key, **args)


@tool("accounting.release_payment", "Release a payment (destructive)", "payments:release", "accounting", destructive=True,
      timeout_s=10, idempotent=False, max_output_chars=1000)
def _pay(sctx, adapter, po_number, idempotency_key=None):
    return adapter.release_payment(po_number, idempotency_key=idempotency_key)


def _trace(sctx, name: str, status: str, key: str | None, *, attempt: int, latency_ms: int, level: int = logging.INFO, **extra):
    tracing.event("tool.call", level, tool=name, status=status, latency_ms=latency_ms, attempt=attempt,
                  idempotency_key=key[:12] if key else None, workflow_id=sctx.workflow.id, step=sctx.step.key, **extra)


def _blocked(sctx, name: str, why: str, code: str = "PERMISSION_BOUNDARY"):
    sctx.audit("tool.blocked", actor_type="ai", actor="Procurement Agent", input={"tool": name},
               result="blocked", reason=why, status="denied")
    sctx.db.commit()
    _trace(sctx, name, "blocked", None, attempt=0, latency_ms=0, level=logging.WARNING, reason=why, code=code)
    # A permission violation is never retried or overridden; a disabled tool waits for an administrator to turn it back on.
    raise FlowException(code, f"Tool '{name}' blocked: {why}", {"tool": name, "reason": why},
                        recoverable=False if code == "PERMISSION_BOUNDARY" else None)


def _executions(sctx, key: str, add: bool = False) -> int:
    """How often this exact call (same workflow, step, tool and arguments) has executed in the current trace.

    Counted per trace, i.e. per engine run, and never across runs: between runs a person has looked at the workflow, and a
    step can legitimately run again many times over its life (re-verification after each corrected invoice). Within one
    run, step retries are bounded by the exception specs (at most 1 + 2 for INTEGRATION_TIMEOUT), so the default limit of
    3 is never reached by a legitimate flow. Without an active trace the count is per step execution."""
    state = tracing.current()
    if state is not None:
        name = f"tool_exec:{key}"
        return int(state.add(name) if add else state.get(name))
    counts = sctx.__dict__.setdefault("_tool_executions", {})
    if add:
        counts[key] = counts.get(key, 0) + 1
    return counts.get(key, 0)


def _loop_detected(sctx, tdef: ToolDef, key: str, executions: int, limit: int):
    details = {"tool": tdef.name, "step": sctx.step.key, "executions": executions, "limit": limit, "idempotency_key": key[:12]}
    reason = (f"Tool '{tdef.name}' already ran {executions} time(s) with the same arguments in step '{sctx.step.key}' "
              f"(limit {limit}); stopping a likely loop")
    sctx.audit("tool.loop_detected", actor_type="system", actor="Tool Harness", input={"tool": tdef.name, "idempotency_key": key},
               output=details, result="blocked", reason=reason, status="denied")
    sctx.db.commit()
    tracing.event("tool.loop_detected", logging.WARNING, workflow_id=sctx.workflow.id, **details)
    _trace(sctx, tdef.name, "blocked", key, attempt=0, latency_ms=0, level=logging.WARNING, reason="loop_detected")
    raise FlowException("TOOL_LOOP_DETECTED", reason, details)


def _audit_output(tdef: ToolDef, output: Any) -> Any:
    """The copy of a tool's output kept in the audit trail, at most ``max_output_chars`` once serialised.

    A larger output is replaced by its short scalar fields plus a marked head-and-tail preview, never cut silently. The
    full output is always in ``ToolExecution.output``."""
    caps = [c for c in (tdef.max_output_chars, settings.tool_audit_output_chars) if c and c > 0]
    if not caps:
        return output
    cap = min(caps)
    text = json.dumps(output, default=str, ensure_ascii=False, sort_keys=True)
    if len(text) <= cap:
        return output
    kept = {k: v for k, v in output.items() if v is None or isinstance(v, (bool, int, float)) or (isinstance(v, str) and len(v) <= 200)} \
        if isinstance(output, dict) else {}
    return {**kept, "_truncated": {"chars": len(text), "cap": cap, "full_output": "tool_executions.output",
                                   "preview": truncate(text, cap, f"{tdef.name} output")}}


def _retry_delay(tdef: ToolDef, adapter, exc: IntegrationError, attempt: int) -> float | None:
    """Seconds to wait before the next in-call attempt, or None when this error is not retried here."""
    if attempt >= max(1, settings.tool_retry_attempts) or not getattr(exc, "transient", False) or isinstance(exc, IntegrationTimeout):
        return None
    if not tdef.is_idempotent(adapter):
        return None
    hint = getattr(exc, "retry_after", None)
    if hint is not None and hint > RETRY_CAP_S:
        return None  # the provider asked for a longer pause than this thread may sleep
    jitter = random.uniform(0.0, min(RETRY_CAP_S, max(settings.retry_backoff, 0.0) * 2 ** (attempt - 1)))
    return max(float(hint), jitter) if hint else jitter


def _failed(sctx, tdef: ToolDef, args: dict, key: str, execution, exc: IntegrationError, adapter, attempt: int, started: float):
    name = tdef.name
    # No adapter means the integration refused before anything was sent (e.g. disconnected), so the outcome is known.
    idempotent = tdef.is_idempotent(adapter) if adapter is not None else tdef.idempotent is True
    timed_out = isinstance(exc, IntegrationTimeout)
    unknown = adapter is not None and not idempotent and isinstance(exc, (IntegrationTimeout, IntegrationServerError))
    details = {"tool": name, "integration": tdef.integration, "attempts": attempt, "idempotent": idempotent, "timeout_s": tdef.timeout_s}
    if unknown:
        code = "TOOL_OUTCOME_UNKNOWN"
        message = (f"Tool '{name}' {'timed out' if timed_out else 'failed on the provider side'} ({exc}). It is not safe to repeat, "
                   "so it was not retried, and whether it took effect is unknown: check the target system and reconcile before retrying.")
        details.update(outcome_unknown=True, auto_retry=False)
        execution.status = "unknown"
    else:
        code = exc.code
        message = f"Tool '{name}' timed out (budget {tdef.timeout_s:g}s): {exc}" if timed_out else str(exc)
        retry_after = getattr(exc, "retry_after", None)
        if retry_after is not None:
            details["retry_after_s"] = retry_after
        if getattr(exc, "transient", False) and not timed_out and idempotent and (attempt > 1 or (retry_after or 0) > RETRY_CAP_S):
            details["auto_retry"] = False  # this layer already retried (or the provider asked for a long pause): no step retries on top
        execution.status = "failed"
    execution.error = message
    sctx.db.commit()
    duration_ms = int((time.perf_counter() - started) * 1000)
    sctx.audit(f"tool.{name}", actor_type="tool", actor=tdef.integration.upper(), input={**args, "idempotency_key": key}, result="error",
               reason=message, status="failed", duration_ms=duration_ms)
    from app.models import Integration
    row = sctx.db.query(Integration).filter(Integration.key == tdef.integration,
                                            Integration.org_id == sctx.workflow.org_id).first()
    if row is not None and "disconnected" not in str(exc):
        row.failures_total += 1
    _trace(sctx, name, "error", key, attempt=attempt, latency_ms=duration_ms, level=logging.WARNING, code=code, error=str(exc))
    raise FlowException(code, message, details) from exc


def _check_elapsed(sctx, tdef: ToolDef, key: str, attempt: int, elapsed_s: float):
    if elapsed_s > tdef.timeout_s:
        tracing.event("tool.slow", logging.WARNING, tool=tdef.name, workflow_id=sctx.workflow.id, step=sctx.step.key, attempt=attempt,
                      latency_ms=int(elapsed_s * 1000), timeout_s=tdef.timeout_s, idempotency_key=key[:12])


def call_tool(sctx, name: str, /, **args):
    tdef = TOOLS.get(name)
    if tdef is None:
        _blocked(sctx, name, "unknown tool")
    if name not in sctx.allowed_tools:
        _blocked(sctx, name, f"not allowed in step '{sctx.step.key}'")
    if tdef.scope not in sctx.definition.agent_scopes:
        _blocked(sctx, name, f"scope '{tdef.scope}' has not been granted to this agent")
    if tdef.destructive and not sctx.ctx.get("human_authorised_destructive"):
        _blocked(sctx, name, "destructive actions require explicit human authorisation")
    if name in settings.disabled_tools:
        _blocked(sctx, name, "disabled by an operator (FF_DISABLED_TOOLS); an administrator must re-enable it", code="TOOL_DISABLED")

    # One stable key per logical workflow step + tool + arguments. A retry after a process crash
    # therefore reuses the same key instead of creating a fresh external operation. Live adapters
    # must forward this key to providers that support idempotency.
    raw_key = json.dumps({"workflow": sctx.workflow.id, "step": sctx.step.id, "tool": name, "args": args},
                         sort_keys=True, separators=(",", ":"), default=str)
    idempotency_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    existing = (sctx.db.query(ToolExecution)
                .filter(ToolExecution.idempotency_key == idempotency_key)
                .first())
    if existing and existing.status == "completed" and tdef.replay:
        sctx.audit("tool.idempotency_replay", actor_type="tool", actor=tdef.integration.upper(),
                   input={"tool": name, "idempotency_key": idempotency_key},
                   output=_audit_output(tdef, existing.output), result="replayed", status="replayed")
        _trace(sctx, name, "replayed", idempotency_key, attempt=0, latency_ms=0)
        return existing.output

    limit = settings.tool_max_identical_calls
    executions = _executions(sctx, idempotency_key)
    if limit > 0 and executions >= limit:
        _loop_detected(sctx, tdef, idempotency_key, executions, limit)
    _executions(sctx, idempotency_key, add=True)

    started = time.perf_counter()
    execution = existing or ToolExecution(workflow_id=sctx.workflow.id, step_id=sctx.step.id, tool_name=name,
                                           idempotency_key=idempotency_key, status="started")
    if existing:
        execution.status = "started"
        execution.error = None
    else:
        sctx.db.add(execution)
    # Persist the in-flight marker before the external call. If the process dies afterwards, the
    # same idempotency key is reused on resume rather than silently generating a new operation.
    sctx.db.commit()
    state = tracing.current()
    attempt, adapter = 0, None
    while True:
        attempt += 1
        if state is not None:
            state.add("tool_calls")
        t0 = time.perf_counter()
        try:
            adapter = get_adapter(sctx.db, tdef.integration, sctx.workflow.org_id)
            output = tdef.handler(sctx, adapter, idempotency_key=idempotency_key, **args)
        except IntegrationError as exc:
            _check_elapsed(sctx, tdef, idempotency_key, attempt, time.perf_counter() - t0)
            delay = _retry_delay(tdef, adapter, exc, attempt)
            if delay is None:
                _failed(sctx, tdef, args, idempotency_key, execution, exc, adapter, attempt, started)
            if state is not None:
                state.add("tool_retries")
            _trace(sctx, name, "retry", idempotency_key, attempt=attempt, latency_ms=int((time.perf_counter() - t0) * 1000),
                   level=logging.WARNING, error=str(exc), backoff_s=round(delay, 3))
            _sleep(delay)
            continue
        except Exception as exc:
            execution.status = "failed"
            execution.error = str(exc)
            sctx.db.commit()
            _trace(sctx, name, "error", idempotency_key, attempt=attempt, latency_ms=int((time.perf_counter() - t0) * 1000),
                   level=logging.WARNING, code=getattr(exc, "code", type(exc).__name__))
            raise
        break
    _check_elapsed(sctx, tdef, idempotency_key, attempt, time.perf_counter() - t0)
    execution.status = "completed"
    execution.output = output
    execution.completed_at = datetime.now(timezone.utc)
    sctx.db.commit()
    duration_ms = int((time.perf_counter() - started) * 1000)
    sctx.audit(f"tool.{name}", actor_type="tool", actor=tdef.integration.upper(),
               input={**args, "idempotency_key": idempotency_key}, output=_audit_output(tdef, output),
               result="ok", status="executed", duration_ms=duration_ms)
    _trace(sctx, name, "ok", idempotency_key, attempt=attempt, latency_ms=duration_ms)
    return output
