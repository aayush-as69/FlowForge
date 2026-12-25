"""Structured trace logging shared by the workflow engine, the tool layer and the LLM client.

One trace id follows one workflow run (or one API request that calls a model) through every step, tool call and model
call. Each event is written as a single JSON line on the ``flowforge.trace`` logger, so any log pipeline can index it.
Values are redacted before they leave the process: e-mail addresses, bearer tokens and API-key-looking strings never
reach the log."""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator

log = logging.getLogger("flowforge.trace")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_BEARER = re.compile(r"(?i)\bbearer\s+[\w\-.~+/=]+")
_KEYLIKE = re.compile(r"\b(?:sk|pk|rk|re|key|api)[-_][\w\-]{12,}\b", re.I)
_MAX_FIELD_CHARS = 500


@dataclass
class TraceState:
    """Counters for one trace. Callers add to them; budgets are checked against them."""

    trace_id: str
    counters: dict[str, float] = field(default_factory=dict)

    def add(self, name: str, amount: float = 1) -> float:
        self.counters[name] = self.counters.get(name, 0) + amount
        return self.counters[name]

    def get(self, name: str) -> float:
        return self.counters.get(name, 0)


_state: contextvars.ContextVar[TraceState | None] = contextvars.ContextVar("flowforge_trace", default=None)


def new_trace_id(prefix: str = "tr") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


@contextlib.contextmanager
def trace_scope(trace_id: str | None = None) -> Iterator[TraceState]:
    """Run the block under one trace. A nested scope keeps the outer trace (and its counters) when no id is given."""
    outer = _state.get()
    if trace_id is None and outer is not None:
        yield outer
        return
    state = TraceState(trace_id or new_trace_id())
    token = _state.set(state)
    try:
        yield state
    finally:
        _state.reset(token)


def current() -> TraceState | None:
    return _state.get()


def current_trace_id() -> str | None:
    state = _state.get()
    return state.trace_id if state else None


def redact(value: Any) -> Any:
    if isinstance(value, str):
        text = _BEARER.sub("Bearer [redacted]", value)
        text = _KEYLIKE.sub("[redacted-key]", text)
        text = _EMAIL.sub("[redacted-email]", text)
        if len(text) > _MAX_FIELD_CHARS:
            text = text[:_MAX_FIELD_CHARS] + f"...[truncated {len(text) - _MAX_FIELD_CHARS} chars]"
        return text
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def event(name: str, level: int = logging.INFO, **fields: Any) -> dict:
    """Write one structured trace event and return it (handy for tests)."""
    record = {"event": name, "trace_id": current_trace_id(), **redact(fields)}
    log.log(level, json.dumps(record, default=str, sort_keys=True))
    return record
