"""Olostep web-data client (https://docs.olostep.com).

Used by the ``market_intel`` adapter to let the procurement agent research live market prices and vendor
signals on the open web. Only the endpoints FlowForge needs are wrapped:

* ``POST /v1/answers``  – an AI research task that searches and browses, answering as structured JSON
* ``POST /v1/scrapes``  – fetch one page as markdown
* ``GET  /user/credits/info`` – cheap authenticated call used as a health check

Everything raised here is an ``IntegrationError`` subclass so the tool layer turns it into a normal workflow
exception. The API key is read from settings and only ever sent server-side."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import settings
from app.integrations.errors import IntegrationError, IntegrationTimeout, IntegrationUnavailable


def configured() -> bool:
    return bool(settings.olostep_api_key)


class OlostepClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float | None = None):
        self.api_key = api_key or settings.olostep_api_key
        self.base_url = (base_url or settings.olostep_base_url).rstrip("/")
        self.timeout = timeout or settings.olostep_timeout
        if not self.api_key:
            raise IntegrationUnavailable("Olostep is not configured (set OLOSTEP_API_KEY)")

    # ------------------------------------------------------------ transport
    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            resp = httpx.request(method, f"{self.base_url}{path}", json=body, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"})
        except httpx.TimeoutException as exc:
            raise IntegrationTimeout(f"Olostep did not answer within {self.timeout:g}s") from exc
        except httpx.HTTPError as exc:
            raise IntegrationUnavailable(f"Olostep could not be reached: {exc.__class__.__name__}") from exc
        if resp.status_code in (401, 402, 403):
            raise IntegrationUnavailable("Olostep rejected the API key or the account is out of credits")
        if resp.status_code == 429:
            raise IntegrationUnavailable("Olostep rate limit reached; retry shortly")
        if resp.status_code in (408, 504):
            raise IntegrationTimeout("Olostep timed out while researching")
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = (resp.json().get("error") or {}).get("message", "")
            except (ValueError, AttributeError):
                pass
            raise IntegrationError(f"Olostep returned HTTP {resp.status_code}" + (f": {detail}" if detail else ""))
        try:
            data = resp.json()
        except ValueError as exc:
            raise IntegrationError("Olostep returned a response that is not JSON") from exc
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------ endpoints
    def answer(self, task: str, json_format: dict | str | None = None) -> dict:
        """Run a research task. Returns ``{"data": <parsed JSON or text>, "sources": [urls], "id": str}``."""
        body: dict[str, Any] = {"task": task, "storage": {"expires_in": "7d"}}
        if json_format is not None:
            body["json_format"] = json_format
        raw = self._request("POST", "/v1/answers", body)
        result = raw.get("result") or {}
        return {"id": raw.get("id"), "data": parse_json_content(result.get("json_content")),
                "sources": clean_sources(result.get("sources"))}

    def scrape_markdown(self, url: str) -> dict:
        raw = self._request("POST", "/v1/scrapes", {"url_to_scrape": url, "formats": ["markdown"]})
        result = raw.get("result") or {}
        return {"id": raw.get("id"), "url": url, "markdown": result.get("markdown_content") or "",
                "title": (result.get("page_metadata") or {}).get("title")}

    def health(self) -> bool:
        self._request("GET", "/user/credits/info")
        return True


# ---------------------------------------------------------------- parsing helpers (pure, unit-tested)
def parse_json_content(value: Any) -> Any:
    """Olostep returns ``json_content`` as a JSON string (sometimes already an object). Fall back to the text."""
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except ValueError:
        return text or None


def clean_sources(sources: Any) -> list[str]:
    """Keep only http(s) URLs: these are shown in the UI and audit trail, so never trust other schemes."""
    if not isinstance(sources, list):
        return []
    out: list[str] = []
    for s in sources:
        if isinstance(s, str) and re.match(r"^https?://", s.strip(), re.I) and s.strip() not in out:
            out.append(s.strip()[:500])
    return out[:10]


def parse_amount(value: Any) -> float | None:
    """'₹82,000', 'Rs. 82000', '82k', 82000 → 82000.0. Anything that is not a clear positive number → None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if not isinstance(value, str):
        return None
    text = value.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|lakh|lac|l)?\b", text)
    if not m:
        return None
    number = float(m.group(1))
    number *= {"k": 1_000, "lakh": 100_000, "lac": 100_000, "l": 100_000}.get(m.group(2) or "", 1)
    return number if number > 0 else None
