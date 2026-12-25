"""Shared plumbing for the live provider clients (Olostep, Crustdata, Resend).

* ``transport_error`` and ``status_error`` turn httpx failures and HTTP statuses into the right ``IntegrationError``
  subclass, so the tool layer can tell a call that may simply be made again (timeout, 429, 5xx, never connected) from
  one that will fail the same way (4xx) or whose outcome is unknown (``OutcomeUnknown``).
* ``parse_retry_after`` reads a Retry-After header in either of its forms (seconds or an HTTP date), bounded.
* ``clean_text`` / ``fit`` make outside text safe to store and show: control characters removed and long text cut
  with a visible marker, never silently.
* ``traced`` writes one ``integration.http`` trace event per HTTP call: provider, method, path, status and latency.
  No keys, headers or bodies are logged."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

import httpx

from app.agents.prompting import truncate
from app.core import tracing
from app.integrations.errors import (
    IntegrationError, IntegrationRateLimited, IntegrationServerError, IntegrationTimeout, IntegrationUnavailable,
)

MAX_RETRY_AFTER = 300.0  # never honour a provider asking us to wait longer than five minutes
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


class IntegrationUnreachable(IntegrationUnavailable):
    """The connection was never established, so the provider never saw the request: repeating it is safe."""

    transient = True


class OutcomeUnknown(IntegrationTimeout):
    """The request may have reached the provider and taken effect (mail sent, credits spent) before the answer was
    lost. Not transient: repeating it blindly could do the thing twice, so the caller has to reconcile first."""

    transient = False


def parse_retry_after(value: str | None, now: datetime | None = None, cap: float = MAX_RETRY_AFTER) -> float | None:
    """Seconds to wait from a Retry-After value ("120" or "Wed, 21 Oct 2026 07:28:00 GMT"), clamped to ``0..cap``."""
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - (now or datetime.now(timezone.utc))).total_seconds()
    if seconds != seconds:  # NaN
        return None
    return round(min(max(seconds, 0.0), cap), 3)


def clean_text(value: Any, cap: int | None = None, label: str = "text") -> str:
    """Outside text as a plain string: control and bidi-override characters removed, long text cut head+tail with a marker."""
    if value is None:
        return ""
    text = _CONTROL.sub("", str(value)).replace("\r\n", "\n").replace("\r", "\n").strip()
    return truncate(text, cap, label) if cap else text


def fit(value: Any, cap: int) -> str:
    """Like ``clean_text`` for short display fields: the result, marker included, is at most ``cap`` characters."""
    text = clean_text(value)
    if len(text) <= cap:
        return text
    keep = cap
    for _ in range(4):  # the marker's length depends on the count it reports; settle it
        marker = f"…[{len(text) - keep} more chars cut]"
        if keep == cap - len(marker):
            break
        keep = max(cap - len(marker), 0)
    return (text[:keep] + marker)[:cap]


def clean_tree(value: Any, cap: int = 2000, depth: int = 0) -> Any:
    """Every string in a parsed JSON value cleaned and capped; lists and objects bounded, so one answer stays small."""
    if isinstance(value, str):
        return clean_text(value, cap, "provider text")
    if depth >= 4:
        return None
    if isinstance(value, list):
        return [clean_tree(v, cap, depth + 1) for v in value[:25]]
    if isinstance(value, dict):
        return {fit(k, 80): clean_tree(v, cap, depth + 1) for k, v in list(value.items())[:40]}
    return value if isinstance(value, (int, float, bool)) or value is None else clean_text(value, cap)


def safe_detail(text: Any, cap: int = 200) -> str:
    """A provider's error message, fit to quote in our own error: cleaned, redacted of key-like strings, short."""
    return fit(tracing.redact(clean_text(text)), cap)


def transport_error(provider: str, exc: Exception, timeout: float) -> IntegrationError:
    if isinstance(exc, (httpx.ConnectTimeout, httpx.PoolTimeout)):
        return IntegrationTimeout(f"{provider} did not accept a connection within {timeout:g}s")
    if isinstance(exc, httpx.TimeoutException):
        return IntegrationTimeout(f"{provider} did not answer within {timeout:g}s")
    if isinstance(exc, httpx.ConnectError):
        return IntegrationUnreachable(f"{provider} could not be reached: {exc.__class__.__name__}")
    # the request may have been written before the connection broke, so this is not marked safe to repeat
    return IntegrationUnavailable(f"{provider} could not be reached: {exc.__class__.__name__}")


def headers_of(resp: Any) -> Any:
    return getattr(resp, "headers", None) or {}


def status_error(provider: str, status: int, resp: Any = None, detail: str = "") -> IntegrationError:
    """The error for an HTTP failure status that no provider-specific rule claimed first."""
    tail = f": {safe_detail(detail)}" if detail else ""
    if status == 429:
        return IntegrationRateLimited(f"{provider} rate limit reached; retry shortly",
                                      parse_retry_after(headers_of(resp).get("Retry-After")))
    if status in (408, 504):
        return IntegrationTimeout(f"{provider} timed out (HTTP {status})")
    if status >= 500:
        return IntegrationServerError(f"{provider} failed with HTTP {status}")
    return IntegrationError(f"{provider} returned HTTP {status}{tail}")


def traced(provider: str, method: str, path: str, send: Callable[[], Any], **extra: Any) -> Any:
    """Run one HTTP call and record its status and latency (``status`` is None when no response came back)."""
    started = time.perf_counter()
    try:
        resp = send()
    except Exception as exc:
        tracing.event("integration.http", provider=provider, method=method, path=path, status=None, error=exc.__class__.__name__,
                      latency_ms=round((time.perf_counter() - started) * 1000), **extra)
        raise
    tracing.event("integration.http", provider=provider, method=method, path=path, status=getattr(resp, "status_code", None),
                  latency_ms=round((time.perf_counter() - started) * 1000), **extra)
    return resp
