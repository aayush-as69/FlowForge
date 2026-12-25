"""Thin, optional LLM client (OpenAI-compatible chat API). Credentials come from the environment and
are only ever used server-side. When no key is configured, or the kill switch LLM_DISABLED=1 is set, callers fall back to
deterministic logic.

Every call is bounded: transient failures (timeouts, connection errors, HTTP 429 and 5xx) are retried a few times with
full-jitter exponential backoff, output is capped at ``llm_max_output_tokens`` and a reply cut off at that cap is discarded,
and each trace has a budget of calls and tokens. Anything that goes wrong returns None, never an exception, so the AI layer
can not break the platform. ``complete_model`` validates the reply against a Pydantic model and feeds the exact validation
error back to the model before giving up."""
from __future__ import annotations

import hashlib
import json
import logging
import random
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core import tracing
from app.core.config import settings

log = logging.getLogger("flowforge.llm")

M = TypeVar("M", bound=BaseModel)

BACKOFF_CAP_S = 8.0  # longest single wait between two attempts
MAX_RETRY_AFTER_S = 10.0  # a provider asking us to wait longer than this is treated as down for this call
_ESTIMATED_CHARS_PER_TOKEN = 4
_sleep = time.sleep  # tests replace this to observe waits without waiting


def _transport(payload: dict, timeout: float) -> dict:
    """The only place that talks to the provider. Tests and evals replace it to run offline."""
    resp = httpx.post(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {settings.llm_api_key}"},
        json=payload, timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def available() -> bool:
    return bool(settings.llm_api_key) and not settings.llm_disabled


def engine_name() -> str:
    return f"llm:{settings.llm_model}" if available() else "heuristic"


def _backoff(attempt: int) -> float:
    """Full jitter: a random wait between 0 and the capped exponential step, so retrying workers do not move in step."""
    return random.uniform(0, min(BACKOFF_CAP_S, settings.retry_backoff * 2 ** attempt))


def _retry_after(exc: httpx.HTTPStatusError) -> float | None:
    try:
        return max(float(exc.response.headers.get("retry-after", "")), 0.0)
    except (TypeError, ValueError):
        return None  # absent, or an HTTP date: fall back to our own backoff


def _transient(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError))


def _error_label(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http_{exc.response.status_code}"
    return type(exc).__name__


def _prompt_hash(messages: list[dict]) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _within_budget(state: tracing.TraceState | None, messages: list[dict]) -> bool:
    """Check the per-trace budgets before a call. A non-positive limit means no limit."""
    if state is None:
        return True
    calls = state.get("llm_calls")
    used = state.get("llm_input_tokens") + state.get("llm_output_tokens")
    estimate = sum(len(str(m.get("content") or "")) for m in messages) // _ESTIMATED_CHARS_PER_TOKEN + settings.llm_max_output_tokens
    over_calls = 0 < settings.llm_max_calls_per_trace <= calls
    over_tokens = settings.llm_max_tokens_per_trace > 0 and used + estimate > settings.llm_max_tokens_per_trace
    if over_calls or over_tokens:
        tracing.event("llm.budget_exceeded", logging.WARNING, model=settings.llm_model, calls=int(calls), tokens=int(used),
                      estimated_next=int(estimate), max_calls=settings.llm_max_calls_per_trace,
                      max_tokens=settings.llm_max_tokens_per_trace, reason="calls" if over_calls else "tokens")
        return False
    return True


def _chat(messages: list[dict], json_mode: bool) -> str | None:
    """One logical model call: up to ``llm_max_retries`` extra attempts on transient errors. Returns the reply text or None."""
    if not available():
        return None
    payload = {"model": settings.llm_model, "messages": messages, "temperature": 0, "max_tokens": settings.llm_max_output_tokens}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    prompt_hash = _prompt_hash(messages)
    state = tracing.current()
    attempts = max(settings.llm_max_retries, 0) + 1
    for attempt in range(attempts):
        if not _within_budget(state, messages):
            return None
        if state is not None:
            state.add("llm_calls")
        started = time.monotonic()
        info = {"model": settings.llm_model, "attempt": attempt + 1, "prompt_sha256": prompt_hash, "json_mode": json_mode}
        try:
            resp = _transport(payload, settings.llm_timeout)
        except Exception as exc:  # noqa: BLE001 - never let the AI layer break the platform
            latency = round((time.monotonic() - started) * 1000)
            retry = _transient(exc) and attempt + 1 < attempts
            wait = None
            if retry:
                wait = _retry_after(exc) if isinstance(exc, httpx.HTTPStatusError) else None
                if wait is not None and wait > MAX_RETRY_AFTER_S:
                    retry = False  # the provider wants a long pause; fall back now instead of holding the request
                elif wait is None:
                    wait = _backoff(attempt)
            tracing.event("llm.call", logging.WARNING, **info, latency_ms=latency, status="retrying" if retry else "failed",
                          error=_error_label(exc), transient=_transient(exc))
            if not retry:
                log.warning("LLM call failed: %s", _error_label(exc))
                return None
            _sleep(wait or 0)
            continue
        latency = round((time.monotonic() - started) * 1000)
        try:
            choice = resp["choices"][0]
            content = choice["message"].get("content")
            finish = choice.get("finish_reason")
            usage = resp.get("usage") or {}
            in_tok, out_tok = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
            tracing.event("llm.call", logging.WARNING, **info, latency_ms=latency, status="failed", error=f"bad_response:{type(exc).__name__}")
            log.warning("LLM call returned an unexpected response shape")
            return None
        if state is not None:
            state.add("llm_input_tokens", in_tok)
            state.add("llm_output_tokens", out_tok)
        ok = finish in (None, "stop") and isinstance(content, str) and content.strip() != ""
        status = "ok" if ok else (f"finish_{finish}" if finish not in (None, "stop") else "empty")
        tracing.event("llm.call", logging.INFO if ok else logging.WARNING, **info, latency_ms=latency, input_tokens=in_tok,
                      output_tokens=out_tok, finish_reason=finish, status=status)
        if not ok:
            # A reply cut off at max_tokens (or filtered) is never parsed: retrying with the same budget would fail the same way.
            log.warning("LLM reply discarded (%s)", status)
            return None
        return content
    return None


def _messages(system: str, user: str) -> list[dict]:
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ())) or "(root)"
        parts.append(f"{loc}: {err.get('msg', 'invalid')}")
    return "; ".join(parts)[:1500]


def complete_model(system: str, user: str, model_cls: type[M]) -> M | None:
    """Ask for a JSON object and validate it as ``model_cls``.

    A reply that is not JSON or does not validate is shown back to the model with the exact error, up to
    ``llm_validation_retries`` times. After that, or on any transport failure, this fails closed and returns None."""
    if not available():
        return None
    messages = _messages(system, user)
    rounds = max(settings.llm_validation_retries, 0) + 1
    error = ""
    for attempt in range(rounds):
        raw = _chat(messages, json_mode=True)
        if raw is None:
            return None  # transport, budget or stop-reason failure: a re-ask would not help
        try:
            return model_cls.model_validate(json.loads(raw))
        except json.JSONDecodeError as exc:
            error = f"the reply was not valid JSON ({exc.msg} at position {exc.pos})"
        except ValidationError as exc:
            error = _validation_message(exc)
        if attempt + 1 < rounds:
            tracing.event("llm.validation_retry", logging.INFO, model=settings.llm_model, schema=model_cls.__name__, attempt=attempt + 1, error=error)
            messages = [*messages, {"role": "assistant", "content": raw[:4000]},
                        {"role": "user", "content": f"Your reply did not match the required schema: {error}. "
                                                    "Reply again with ONLY a corrected JSON object."}]
    tracing.event("llm.validation_failed", logging.WARNING, model=settings.llm_model, schema=model_cls.__name__, attempts=rounds, error=error)
    log.warning("LLM reply failed %s validation after %d attempt(s)", model_cls.__name__, rounds)
    return None


def complete_json(system: str, user: str) -> dict | None:
    """Unvalidated JSON object, kept for callers without a schema. Prefer ``complete_model``."""
    raw = _chat(_messages(system, user), json_mode=True)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def complete_text(system: str, user: str) -> str | None:
    return _chat(_messages(system, user), json_mode=False)
