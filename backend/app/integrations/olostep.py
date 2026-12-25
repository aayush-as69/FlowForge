"""Olostep web-data client (https://docs.olostep.com).

Used by the ``market_intel`` adapter to let the procurement agent research live market prices and vendor
signals on the open web. Only the endpoints FlowForge needs are wrapped:

* ``POST /v1/answers``  – an AI research task that searches and browses, answering as structured JSON
* ``POST /v1/scrapes``  – fetch one page as markdown
* ``GET  /user/credits/info`` – cheap authenticated call used as a health check

Everything raised here is an ``IntegrationError`` subclass so the tool layer turns it into a normal workflow
exception: a timeout, a 429 (with the Retry-After it asked for) and a 5xx are transient, a refused key or a bad request
is not. Olostep takes no idempotency key, so an answer or scrape repeated after a timeout runs (and is billed) again;
both only read the web, so a repeat changes nothing but the credit count. Everything that comes back is outside text:
it is projected to the fields FlowForge uses, cleaned of control characters, capped with a visible marker and marked
``untrusted``. The API key is read from settings and only ever sent server-side."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import settings
from app.integrations import _http
from app.integrations.errors import IntegrationError, IntegrationTimeout, IntegrationUnavailable

PROVIDER = "Olostep"
SCRAPE_CAP = 50_000  # chars of page markdown kept for evidence checks; the rest is cut with a marker
ANSWER_FIELD_CAP = 2_000  # chars per string in a research answer


def configured() -> bool:
    return bool(settings.olostep_api_key)


class OlostepClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float | None = None, *,
                 http: httpx.Client | None = None):
        self.api_key = api_key or settings.olostep_api_key
        self.base_url = (base_url or settings.olostep_base_url).rstrip("/")
        self.timeout = timeout or settings.olostep_timeout
        self._http = http  # a test transport; module-level httpx.request otherwise
        if not self.api_key:
            raise IntegrationUnavailable("Olostep is not configured (set OLOSTEP_API_KEY)")

    # ------------------------------------------------------------ transport
    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        send = (self._http or httpx).request
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            resp = _http.traced("olostep", method, path, lambda: send(method, f"{self.base_url}{path}", json=body,
                                                                     timeout=self.timeout, headers=headers))
        except httpx.HTTPError as exc:
            raise _http.transport_error(PROVIDER, exc, self.timeout) from exc
        if resp.status_code in (401, 402, 403):
            raise IntegrationUnavailable("Olostep rejected the API key or the account is out of credits")
        if resp.status_code in (408, 504):
            raise IntegrationTimeout("Olostep timed out while researching")
        if resp.status_code >= 400:
            detail = ""
            if resp.status_code < 500 and resp.status_code != 429:
                try:
                    detail = (resp.json().get("error") or {}).get("message", "")
                except (ValueError, AttributeError):
                    pass
            raise _http.status_error(PROVIDER, resp.status_code, resp, detail)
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
        return {"id": _http.fit(raw.get("id"), 80) or None,
                "data": _http.clean_tree(parse_json_content(result.get("json_content")), ANSWER_FIELD_CAP),
                "sources": clean_sources(result.get("sources")), "untrusted": True}

    def scrape_markdown(self, url: str) -> dict:
        """One page as markdown. The text is web content: a cap keeps head and tail with a marker, and ``truncated``
        says so, so a price-evidence check knows it did not see the whole page."""
        raw = self._request("POST", "/v1/scrapes", {"url_to_scrape": url, "formats": ["markdown"]})
        result = raw.get("result") or {}
        text = _http.clean_text(result.get("markdown_content"))
        return {"id": _http.fit(raw.get("id"), 80) or None, "url": url, "markdown": _http.clean_text(text, SCRAPE_CAP, "page markdown"),
                "chars": len(text), "truncated": len(text) > SCRAPE_CAP,
                "title": _http.fit((result.get("page_metadata") or {}).get("title"), 300) or None, "untrusted": True}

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
        url = _http.clean_text(s) if isinstance(s, str) else ""
        if re.match(r"^https?://\S+$", url, re.I) and len(url) <= 500 and url not in out:  # an over-long URL is dropped, not cut
            out.append(url)
    return out[:10]


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_MULTIPLIER = {"k": 1_000, "lakh": 100_000, "lac": 100_000, "l": 100_000}


def parse_amount(value: Any) -> float | None:
    """'₹82,000', 'Rs. 82000', '82k', 1.5 lakh → a positive number. Anything with zero or *several* distinct numbers
    ('16GB product, ₹80,000', '70,000 - 90,000') is ambiguous and returns None rather than guessing."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if not isinstance(value, str):
        return None
    text = value.lower()
    found = _NUMBER.findall(text)
    if len({f.replace(",", "") for f in found}) != 1:
        return None
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lac|l)?\b", text)
    if not m:
        return None
    try:
        number = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    number *= _MULTIPLIER.get(m.group(2) or "", 1)
    return number if number > 0 else None


_CUT_MARKER = re.compile(r"\[truncated \d+ chars of [^\]\n]{0,60}\]")


def price_in_text(text: str, amount: float) -> bool:
    """True if ``amount`` appears as a standalone price in page text, in plain, western (82,000) or Indian (1,00,000) grouping.
    Our own truncation marker is removed first: the count it reports is not a price on the page."""
    if not text or not amount or amount <= 0:
        return False
    text = _CUT_MARKER.sub(" ", text)
    whole = int(round(amount))
    digits = str(whole)
    variants = {digits, f"{whole:,}"}
    if len(digits) > 3:  # Indian grouping: last three digits, then pairs
        head, tail = digits[:-3], digits[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        variants.add(",".join(([head] if head else []) + pairs + [tail]))
    for v in variants:
        if re.search(rf"(?<![\d,.]){re.escape(v)}(?:\.0{{1,2}})?(?![\d]|,\d)", text):
            return True
    return False
