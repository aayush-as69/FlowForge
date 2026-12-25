"""Crustdata client (https://docs.crustdata.com): live people, company and job data.

One small typed wrapper over the endpoints FlowForge needs, all on API version 2025-11-01:

* ``POST /company/search`` and ``/company/search/autocomplete``
* ``POST /company/enrich``
* ``POST /person/search``, ``/person/enrich``, ``/person/contact/enrich``
* ``POST /job/search``

Search first, enrich only what you need: search costs about 0.03 credits per result, company enrich 2 and person
enrich 1 or more per record. Every response's ``X-Credits-Used`` is added to ``client.credits_used`` so a caller can
stop on a budget. 429 and 5xx responses are retried here with the server's Retry-After or exponential backoff with
jitter; when retries run out the error says so in its class (``IntegrationRateLimited`` with ``retry_after``,
``IntegrationServerError``), and a 4xx is a non-transient ``IntegrationError``.

Crustdata takes no idempotency key. Searches are retried after a timeout (a few hundredths of a credit at most), but an
enrich call is not: it may already have been billed, so its timeout is raised as ``OutcomeUnknown`` (not transient)
and nobody repeats it blindly. The key is read from ``CRUSTDATA_API_KEY`` and only ever sent server-side."""
from __future__ import annotations

import random
import re
import time
from typing import Any, Callable, Literal, TypedDict

import httpx

from app.core.config import settings
from app.integrations import _http
from app.integrations.errors import IntegrationError, IntegrationUnavailable

API_VERSION = "2025-11-01"
MAX_BATCH = 25  # identifiers per person enrich / contact enrich call
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
SPENDING_RETRY_STATUSES = frozenset({429, 503})  # an enrich call is re-sent only when the server said it did not take it
SPENDING_PATHS = frozenset({"/company/enrich", "/person/enrich", "/person/contact/enrich"})  # billed per record, never re-sent on timeout
PROVIDER = "Crustdata"

Operator = Literal["=", "!=", "<", "=<", ">", "=>", "in", "not_in", "is_null", "is_not_null", "has_all",
                   "(.)", "(!)", "[.]", "geo_distance", "geo_exclude", "geo_polygon"]  # note: >= and <= are not supported


class Condition(TypedDict):
    field: str
    type: Operator
    value: Any


class Group(TypedDict):
    op: Literal["and", "or", "all_of"]
    conditions: list["Condition | Group"]


Filter = Condition | Group


class Sort(TypedDict):
    field: str
    order: Literal["asc", "desc"]


class CompanySearchResult(TypedDict, total=False):
    companies: list[dict]
    next_cursor: str | None
    total_count: int | None


class PersonSearchResult(TypedDict, total=False):
    profiles: list[dict]
    next_cursor: str | None
    total_count: int | None


class JobSearchResult(TypedDict, total=False):
    job_listings: list[dict]
    aggregations: list[dict]
    next_cursor: str | None
    total_count: int | None


class CreditBudgetExceeded(IntegrationError):
    """Stopped before spending: the next call would take usage past the budget."""
    code = "CREDIT_BUDGET_EXCEEDED"


def configured() -> bool:
    return bool(settings.crustdata_api_key)


def and_(*conditions: Filter) -> Group:
    return {"op": "and", "conditions": list(conditions)}


def or_(*conditions: Filter) -> Group:
    return {"op": "or", "conditions": list(conditions)}


def cond(field: str, type_: Operator, value: Any) -> Condition:
    return {"field": field, "type": type_, "value": value}


class CrustdataClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float | None = None, *,
                 http: httpx.Client | None = None, max_retries: int = 4, backoff: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key or settings.crustdata_api_key
        if not self.api_key:
            raise IntegrationUnavailable("Crustdata is not configured (set CRUSTDATA_API_KEY)")
        self.base_url = (base_url or settings.crustdata_base_url).rstrip("/")
        self.timeout = timeout or settings.crustdata_timeout
        self.max_retries, self.backoff, self._sleep = max_retries, backoff, sleep
        self._http = http or httpx.Client(timeout=self.timeout)
        self.credits_used = 0.0

    # ------------------------------------------------------------ transport
    def _delay(self, resp: httpx.Response | None, attempt: int) -> float:
        """Server hint first (Retry-After, then X-RateLimit-Reset seconds), else exponential backoff with jitter."""
        for header in ("Retry-After", "X-RateLimit-Reset"):
            hinted = _http.parse_retry_after(resp.headers.get(header), cap=60.0) if resp is not None else None
            if hinted:
                return hinted
        return min(self.backoff * (2 ** attempt), 30.0) * (0.5 + random.random() / 2)

    def _post(self, path: str, body: dict) -> Any:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", "x-api-version": API_VERSION}
        resp: httpx.Response | None = None
        spends = path in SPENDING_PATHS
        retry_on = SPENDING_RETRY_STATUSES if spends else RETRY_STATUSES
        for attempt in range(self.max_retries + 1):
            try:
                resp = _http.traced("crustdata", "POST", path, lambda: self._http.post(
                    f"{self.base_url}{path}", json=body, headers=headers, timeout=self.timeout), attempt=attempt)
            except httpx.TimeoutException as exc:
                if spends and not isinstance(exc, (httpx.ConnectTimeout, httpx.PoolTimeout)):
                    raise _http.OutcomeUnknown(
                        f"Crustdata did not answer {path} within {self.timeout:g}s. The call may already have spent credits, "
                        "so it was not repeated; check usage before trying again.") from exc
                if attempt == self.max_retries:
                    raise _http.transport_error(PROVIDER, exc, self.timeout) from exc
                self._sleep(self._delay(None, attempt))
                continue
            except httpx.HTTPError as exc:
                # only a connection that never opened is safe to try again; a broken one may have delivered the request
                if attempt == self.max_retries or not isinstance(exc, httpx.ConnectError):
                    raise _http.transport_error(PROVIDER, exc, self.timeout) from exc
                self._sleep(self._delay(None, attempt))
                continue
            try:
                self.credits_used += float(resp.headers.get("X-Credits-Used", 0) or 0)
            except ValueError:
                pass
            if resp.status_code in retry_on and attempt < self.max_retries:
                self._sleep(self._delay(resp, attempt))
                continue
            break
        assert resp is not None
        if spends and resp.status_code in (408, 504):
            raise _http.OutcomeUnknown(f"Crustdata timed out on {path} (HTTP {resp.status_code}). The call may already have spent "
                                       "credits, so it was not repeated; check usage before trying again.")
        return self._parse(resp)

    @staticmethod
    def _parse(resp: httpx.Response) -> Any:
        status = resp.status_code
        if status < 400:
            try:
                return resp.json()
            except ValueError as exc:
                raise IntegrationError("Crustdata returned a response that is not JSON") from exc
        if status == 401:
            raise IntegrationUnavailable("Crustdata rejected the API key")
        if status == 402:
            raise IntegrationUnavailable("Crustdata account is out of credits")
        if status == 403:
            raise IntegrationUnavailable("This Crustdata key has no access to that endpoint")
        detail = ""
        if status < 500 and status != 429:
            try:
                data = resp.json()
                err = data.get("error")
                # Errors are {"error": "...", "description"|"reason": "..."} or {"error": {"type", "message"}} for rate limits.
                detail = (err.get("message", "") if isinstance(err, dict) else data.get("description") or data.get("reason") or err or "")
            except (ValueError, AttributeError):
                pass
        raise _http.status_error(PROVIDER, status, resp, detail)

    # ------------------------------------------------------------ company
    def company_search(self, *, filters: Filter | None = None, search: dict | None = None, fields: list[str] | None = None,
                       sorts: list[Sort] | None = None, limit: int = 20, cursor: str | None = None) -> CompanySearchResult:
        """Filter-only search allows limit 1..1000 and sorts; ranked search (``search={"query", "mode"}``) allows 1..100 and no sorts."""
        if filters is None and search is None:
            raise ValueError("company_search needs filters, a search query, or both")
        body: dict[str, Any] = {"limit": limit}
        for key, value in (("filters", filters), ("search", search), ("fields", fields), ("sorts", sorts), ("cursor", cursor)):
            if value:
                body[key] = value
        return self._post("/company/search", body)

    def company_autocomplete(self, field: str, query: str = "", limit: int = 20) -> list[str]:
        """Exact stored values for a company filter field (use these strings in ``in`` / ``=`` conditions)."""
        data = self._post("/company/search/autocomplete", {"field": field, "query": query, "limit": min(limit, 100)})
        return [s["value"] for s in data.get("suggestions", []) if isinstance(s, dict) and s.get("value")]

    def company_enrich(self, *, domains: list[str] | None = None, names: list[str] | None = None,
                       profile_urls: list[str] | None = None, company_ids: list[int] | None = None,
                       fields: list[str] | None = None, exact_match: bool | None = None) -> list[dict]:
        """One identifier type per call. ``fields`` defaults server-side to basic_info only; name funding/headcount/people to get them."""
        given = {k: v for k, v in (("domains", domains), ("names", names), ("professional_network_profile_urls", profile_urls),
                                   ("crustdata_company_ids", company_ids)) if v}
        if len(given) != 1:
            raise ValueError("company_enrich takes exactly one identifier type")
        body: dict[str, Any] = {**given}
        if fields:
            body["fields"] = fields
        if exact_match is not None:
            body["exact_match"] = exact_match
        return self._post("/company/enrich", body)

    # ------------------------------------------------------------ person
    def person_search(self, *, filters: Filter, fields: list[str] | None = None, sorts: list[Sort] | None = None,
                      limit: int = 20, cursor: str | None = None) -> PersonSearchResult:
        body: dict[str, Any] = {"filters": filters, "limit": limit}
        for key, value in (("fields", fields), ("sorts", sorts), ("cursor", cursor)):
            if value:
                body[key] = value
        return self._post("/person/search", body)

    def person_enrich(self, profile_urls: list[str], fields: list[str] | None = None) -> list[dict]:
        if not 0 < len(profile_urls) <= MAX_BATCH:
            raise ValueError(f"person_enrich takes 1 to {MAX_BATCH} profile URLs per call")
        body: dict[str, Any] = {"professional_network_profile_urls": profile_urls}
        if fields:
            body["fields"] = fields
        return self._post("/person/enrich", body)

    def person_contact_enrich(self, *, profile_urls: list[str] | None = None, business_emails: list[str] | None = None,
                              person_ids: list[int] | None = None, fields: list[str] | None = None,
                              verified: bool = False) -> list[dict]:
        """Work email / phone for people you already picked (the most expensive call: up to 5.5 credits each)."""
        given = {k: v for k, v in (("professional_network_profile_urls", profile_urls), ("business_emails", business_emails),
                                   ("crustdata_person_ids", person_ids)) if v}
        if len(given) != 1:
            raise ValueError("person_contact_enrich takes exactly one identifier type")
        if len(next(iter(given.values()))) > MAX_BATCH:
            raise ValueError(f"person_contact_enrich takes at most {MAX_BATCH} identifiers per call")
        body: dict[str, Any] = {**given, "verified": verified}
        if fields:
            body["fields"] = fields
        return self._post("/person/contact/enrich", body)

    # ------------------------------------------------------------ jobs
    def job_search(self, *, filters: Filter | None = None, fields: list[str] | None = None, sorts: list[Sort] | None = None,
                   limit: int = 20, cursor: str | None = None, aggregations: list[dict] | None = None) -> JobSearchResult:
        body: dict[str, Any] = {"limit": limit}
        for key, value in (("filters", filters), ("fields", fields), ("sorts", sorts), ("cursor", cursor), ("aggregations", aggregations)):
            if value:
                body[key] = value
        return self._post("/job/search", body)


# ---------------------------------------------------------------- provider output (outside data: cleaned and bounded)
_PROFILE_URL = re.compile(r"^https?://\S+$", re.I)


def text_field(value: Any, cap: int = 200) -> str | None:
    """A company or person string from Crustdata: control characters removed, cut with a marker past ``cap``."""
    if value is None or isinstance(value, (dict, list)):
        return None
    return _http.fit(value, cap) or None


def url_field(value: Any) -> str | None:
    """Only a plain http(s) URL survives; anything else (another scheme, spaces, an over-long value) becomes None."""
    url = _http.clean_text(value) if isinstance(value, str) else ""
    return url if _PROFILE_URL.match(url) and len(url) <= 500 else None


def number_field(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value == value else None  # drop NaN


def id_field(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def paginate(fetch: Callable[..., dict], key: str, max_items: int, **kwargs: Any):
    """Yield items across cursor pages (keep filters/sorts/fields identical on every page, as the API requires)."""
    cursor, seen = None, 0
    while seen < max_items:
        page = fetch(**kwargs, cursor=cursor)
        for item in page.get(key, []):
            yield item
            seen += 1
            if seen >= max_items:
                return
        cursor = page.get("next_cursor")
        if not cursor:
            return
