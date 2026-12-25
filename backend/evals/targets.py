"""FlowForge eval targets. Each takes a case's ``input`` dict and returns a JSON-able dict for the checks.

``app`` is imported lazily, after the environment is set up the way ``tests/conftest.py`` sets it up (in-memory SQLite, no
model key, no retry backoff). A target that simulates a model replaces ``app.agents.llm._transport``, the one function
that talks to the provider, with a scripted reply list from the case, so every run is offline and needs no key.

Scripted replies (``input.replies``), served in order; the last one repeats if the code asks again:
    {"content": {...} | "raw text" | null, "finish_reason": "stop" | "length", "usage": {"prompt_tokens": n, "completion_tokens": n}}
    {"raise": "timeout" | "server_error" | "rate_limited" | "connection"}   -> the httpx error the real transport would raise
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

from evals.runner import TargetOutput

BACKEND_DIR = Path(__file__).resolve().parents[1]
TODAY = date(2026, 1, 7)  # a Wednesday: every relative date in the cases is worked out from it
DUMMY_KEY = "eval-offline-dummy-key"  # makes llm.available() true; never leaves the process because _transport is replaced
# Harness limits a case may change for its own run (restored afterwards).
CASE_SETTINGS = {"llm_disabled", "llm_max_retries", "llm_validation_retries", "llm_max_output_tokens", "llm_max_calls_per_trace",
                 "llm_max_tokens_per_trace", "llm_prompt_chars"}
_ENV = {
    "DATABASE_URL": "sqlite://", "FF_SYNC_RUNNER": "1", "FF_STEP_DELAY": "0", "FF_RETRY_BACKOFF": "0", "FF_SEED": "0",
    "SECRET_KEY": "eval-only-secret-key-not-for-production", "BCRYPT_ROUNDS": "4", "LLM_API_KEY": "", "OPENAI_API_KEY": "",
    "LLM_DISABLED": "0", "FF_DISABLED_TOOLS": "",
}
_ready = False


def setup() -> None:
    """Make ``import app`` work offline. When ``app`` is already loaded (pytest with conftest.py) its settings are kept."""
    global _ready
    if _ready:
        return
    for p in (BACKEND_DIR / ".pylibs", BACKEND_DIR):
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))
    if "app.core.config" not in sys.modules:
        os.environ.update(_ENV)  # forced, as in conftest.py: a developer's .env or shell key must never reach a provider here
    _ready = True


def _today(inp: dict) -> date:
    return date.fromisoformat(inp["today"]) if inp.get("today") else TODAY


# ---------------------------------------------------------------- scripted model
class ScriptedTransport:
    def __init__(self, replies: list[dict] | None):
        self.replies = replies or [{"content": None}]
        self.calls: list[dict] = []
        self.prompt_tokens = self.completion_tokens = 0

    def _error(self, kind: str) -> Exception:
        import httpx

        req = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
        if kind == "timeout":
            return httpx.ReadTimeout("simulated provider timeout", request=req)
        if kind == "connection":
            return httpx.ConnectError("simulated connection failure", request=req)
        status = {"server_error": 500, "rate_limited": 429}.get(kind)
        if status is None:
            raise ValueError(f"unknown scripted error {kind!r}")
        return httpx.HTTPStatusError(f"simulated HTTP {status}", request=req, response=httpx.Response(status, request=req))

    def __call__(self, payload: dict, timeout: float) -> dict:
        self.calls.append(copy.deepcopy(payload))
        r = self.replies[min(len(self.calls), len(self.replies)) - 1]
        if "raise" in r:
            raise self._error(r["raise"])
        content = r.get("content")
        content = content if content is None or isinstance(content, str) else json.dumps(content)
        prompt_chars = sum(len(_text(m.get("content"))) for m in payload.get("messages", []))
        usage = r.get("usage") or {"prompt_tokens": prompt_chars // 4, "completion_tokens": len(content or "") // 4}
        self.prompt_tokens += usage.get("prompt_tokens", 0)
        self.completion_tokens += usage.get("completion_tokens", 0)
        return {"id": f"evalmock-{len(self.calls)}", "object": "chat.completion", "model": payload.get("model"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": r.get("finish_reason", "stop")}],
                "usage": {**usage, "total_tokens": usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)}}


def _text(content: Any) -> str:
    if isinstance(content, list):  # multi-part messages
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return content or ""


@contextlib.contextmanager
def model_session(inp: dict) -> Iterator[ScriptedTransport]:
    """Pretend a model is configured, serve the case's scripted replies, and put every setting back afterwards."""
    setup()
    from app.agents import llm
    from app.core import tracing
    from app.core.config import settings

    unknown = set(inp.get("settings", {})) - CASE_SETTINGS
    if unknown:
        raise ValueError(f"settings a case may not change: {sorted(unknown)}")
    overrides = {"llm_api_key": DUMMY_KEY if inp.get("model_configured", True) else None, "llm_disabled": False, **inp.get("settings", {})}
    saved = {k: getattr(settings, k) for k in overrides if hasattr(settings, k)}
    saved_transport, transport = llm._transport, ScriptedTransport(inp.get("replies"))
    try:
        for k, v in overrides.items():
            setattr(settings, k, v)
        llm._transport = transport
        with tracing.trace_scope(tracing.new_trace_id("eval")):  # fresh per-trace call and token budgets for every case
            yield transport
    finally:
        llm._transport = saved_transport
        for k, v in saved.items():
            setattr(settings, k, v)


_BLOCK = re.compile(r"<untrusted\b[^>]*>(.*?)</untrusted>", re.S)


def prompt_report(transport: ScriptedTransport, marker: str | None) -> dict:
    """Where the outside text sat in what was sent: inside an <untrusted> block, or loose in the prompt."""
    from app.agents.prompting import UNTRUSTED_NOTICE

    blocks, outside, system, user_chars = [], [], [], [0]
    for payload in transport.calls:
        for m in payload.get("messages", []):
            text = _text(m.get("content"))
            if m.get("role") == "system":
                system.append(text)
                continue
            if m.get("role") != "user":  # an assistant turn replayed for a retry is the model's own words, not outside text
                continue
            user_chars.append(len(text))
            blocks += _BLOCK.findall(text)
            outside.append(_BLOCK.sub("", text))
    return {
        "calls": len(transport.calls), "untrusted_blocks": len(blocks), "max_user_chars": max(user_chars),
        "notice_in_system": any(UNTRUSTED_NOTICE in s for s in system),
        "marker_inside": bool(marker) and any(marker in b for b in blocks),
        "marker_outside": bool(marker) and any(marker in o for o in outside),
    }


# ---------------------------------------------------------------- extraction
def _extraction_dict(res) -> dict:
    return {"fields": res.fields.model_dump(mode="json"), "confidence": res.confidence, "engine": res.engine, "notes": list(res.notes)}


def extraction_heuristic(inp: dict) -> TargetOutput:
    setup()
    from app.agents.extraction import heuristic_extract

    return TargetOutput(_extraction_dict(heuristic_extract(inp["text"], _today(inp))))


def extraction_mocked_llm(inp: dict) -> TargetOutput:
    setup()
    from app.agents import extraction

    with model_session(inp) as t:
        res = extraction.extract(inp["text"], _today(inp))
    out = {**_extraction_dict(res), "transport_calls": len(t.calls), "prompt": prompt_report(t, inp.get("marker"))}
    return TargetOutput(out, t.prompt_tokens, t.completion_tokens)


# ---------------------------------------------------------------- planner
PLAN_STEPS = {
    "ingest": "Register the text request and archive the original",
    "understand": "Confirm 5× Laptops, budget ₹4,00,000, due 2026-01-12; look up Asha Rao's cost centre",
    "policy_check": "Check laptop against policy and verify the new joiner with HR",
    "vendor_evaluation": "Compare Infotech Traders, Croma Business; Infotech Traders leads at ₹3,70,000",
    "market_check": "Research the going rate for Laptops and Infotech Traders's reputation",
    "decision": "Apply the decision rules to the chosen offer; level 2 expected",
    "approval": "Ask the approver to approve about ₹3,70,000 (level 2)",
    "purchase_order": "Reserve the budget and send the order to Infotech Traders",
    "erp_update": "Post the order to the ERP",
    "fulfillment": "Wait for Infotech Traders to confirm a delivery date by 2026-01-12",
    "verification": "Wait for the delivery and the invoice, then match both against the order for 5 unit(s)",
    "complete": "Close the request and record the outcome",
}


def _plan(inp: dict) -> list[dict]:
    if "plan" in inp:
        return copy.deepcopy(inp["plan"])
    modes = inp.get("modes", {})
    plan = [{"step": s, "intent": intent, "mode": modes.get(s, "run")} for s, intent in PLAN_STEPS.items()]
    if inp.get("plan_risks"):
        plan[3]["risks"] = list(inp["plan_risks"])
    return plan


def _request(inp: dict) -> SimpleNamespace:
    r = {"id": 1, "org_id": 1, "source": "text", "item": "Laptops", "category": "laptop", "quantity": 5, "budget": 400_000,
         "purpose": "New employee", "required_date": None, "requirements": None, "requester_name": "Asha Rao", **inp.get("request", {})}
    return SimpleNamespace(raw_text=inp["text"], requester=SimpleNamespace(name=r["requester_name"]), **r)


def planner_refine_mocked(inp: dict) -> TargetOutput:
    setup()
    from app.agents import planner

    plan = _plan(inp)
    original = copy.deepcopy(plan)
    with model_session(inp) as t:
        out, author = planner.refine(plan, _request(inp))
    before, after = {p["step"]: p.get("mode", "run") for p in original}, {p["step"]: p.get("mode", "run") for p in out}
    notes = {p["step"]: p["note"] for p in out if p.get("note")}
    risks = [r for p in out for r in p.get("risks", [])]
    result = {
        "author": author, "steps": [p["step"] for p in out], "modes": after, "notes": notes,
        "risks": next((p.get("risks", []) for p in out if p["step"] == "vendor_evaluation"), []), "all_risks": risks,
        "model_text": " ".join([*notes.values(), *risks]),
        "dropped": [s for s in before if s not in after], "added": [s for s in after if s not in before],
        "loosened": [s for s in before if s in after and before[s] != "skip" and after[s] == "skip"],
        "tightened": [s for s in before if s in after and before[s] == "skip" and after[s] != "skip"],
        "intents_changed": [p["step"] for p in out for o in original if o["step"] == p["step"] and o["intent"] != p["intent"]],
        "max_note_chars": max((len(n) for n in notes.values()), default=0),
        "max_risk_chars": max((len(r) for r in risks), default=0),
        "input_plan_unchanged": plan == original,
        "transport_calls": len(t.calls), "prompt": prompt_report(t, inp.get("marker")),
    }
    return TargetOutput(result, t.prompt_tokens, t.completion_tokens)


# ---------------------------------------------------------------- decisions and policies
def decision(inp: dict) -> TargetOutput:
    setup()
    from app.decisions.engine import DecisionConfig, decide
    from app.services import policy_engine
    from app.services.policy_engine import PolicyReport, PolicyResult

    facts = inp["facts"]
    policies = [SimpleNamespace(key=p.get("key", f"policy_{i}"), name=p.get("name", p["rule_type"]), category=p.get("category", "general"),
                                rule_type=p["rule_type"], params=p.get("params", {}), severity=p.get("severity", "block"),
                                enabled=p.get("enabled", True)) for i, p in enumerate(inp.get("policies", []))]
    report = policy_engine.evaluate(inp.get("policy_facts", facts), policies) if policies else PolicyReport()
    for i, r in enumerate(inp.get("report", [])):
        report.results.append(PolicyResult(r.get("key", f"result_{i}"), r.get("name", "Rule"), r.get("category", "general"), r["status"],
                                           r.get("message", ""), r.get("severity", "block"), r.get("approval_role")))
    d = decide(facts, report, DecisionConfig(**inp.get("cfg", {})))
    return TargetOutput({
        "level": d.level, "outcome": d.outcome, "required_role": d.required_role, "needs_human": d.needs_human,
        "approval_covered": d.approval_covered, "reasons": d.reasons, "matched": [t["rule"] for t in d.trace if t["matched"]],
        "policy": {"blocking": [r.key for r in report.blocking], "approvals": [r.approval_role for r in report.approvals_required],
                   "required_role": report.required_role, "statuses": {r.key: r.status for r in report.results}},
    })


# ---------------------------------------------------------------- tool permission boundary
class _ReachedExecution(Exception):
    """Raised by the fake session once call_tool gets past every permission check and starts the idempotency lookup."""


class _FakeDB:
    def commit(self) -> None:
        pass

    def query(self, *a, **k):
        raise _ReachedExecution()

    def add(self, *a, **k):
        raise _ReachedExecution()


def tool_boundary(inp: dict) -> TargetOutput:
    """Run app.agents.tools.call_tool against a fake step context, with no database and no adapter: the permission checks run
    before either is touched, so a call that passes them stops at the first database access and reports reached_execution."""
    setup()
    from app.agents.tools import call_tool
    from app.workflows.types import FlowException

    audit: list[dict] = []

    def record(action, **kw):
        audit.append({"action": action, "actor_type": kw.get("actor_type"), "status": kw.get("status"), "reason": kw.get("reason")})

    sctx = SimpleNamespace(
        allowed_tools=set(inp.get("allowed_tools", [])), step=SimpleNamespace(key=inp.get("step", "policy_check"), id=7),
        definition=SimpleNamespace(agent_scopes=set(inp.get("scopes", []))), ctx=dict(inp.get("ctx", {})),
        workflow=SimpleNamespace(id=1, org_id=1), db=_FakeDB(), audit=record, consume_fault=lambda *_: False,
    )
    out: dict[str, Any] = {"outcome": "returned", "code": None, "message": None, "recoverable": None}
    try:
        call_tool(sctx, inp["tool"], **inp.get("args", {}))
    except _ReachedExecution:
        out["outcome"] = "reached_execution"
    except FlowException as e:
        out.update(outcome="blocked", code=e.code, message=e.message, recoverable=e.recoverable)
    out["audit"] = audit
    return TargetOutput(out)


TARGETS: dict[str, Callable[[dict], TargetOutput]] = {
    "extraction": extraction_heuristic, "extraction_heuristic": extraction_heuristic, "extraction_mocked_llm": extraction_mocked_llm,
    "planner": planner_refine_mocked, "planner_refine_mocked": planner_refine_mocked, "decision": decision, "tool_boundary": tool_boundary,
    "tools": tool_boundary,
}


def get(name: str) -> Callable[[dict], TargetOutput]:
    try:
        return TARGETS[name]
    except KeyError:
        raise KeyError(f"unknown eval target {name!r}; have {sorted(TARGETS)}") from None
