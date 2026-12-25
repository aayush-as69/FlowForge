"""Contact enrichment (work email, phone) for people already chosen, with the cost shown before anything is spent.

Prices are Crustdata's published per *matched* person for ``/person/contact/enrich`` (an unmatched identifier is free):
business email 1, personal email 2, phone 2, +0.5 when ``verified`` returns at least one verified business email.
The preview is the worst case (every identifier matches) so it is a ceiling the caller can approve, never an
underestimate. Prices can differ by plan; ``CONTACT_PRICES`` is the one place to change them."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from app.integrations import _http
from app.integrations import crustdata as cd

MAX_PEOPLE = 25  # the API's per-request identifier limit
CONTACT_PRICES = {"business_emails": 1.0, "personal_emails": 2.0, "phone_numbers": 2.0}
VERIFIED_ADDON = 0.5
DEFAULT_TYPES = ("business_emails",)
_URL = re.compile(r"^https?://[^\s]+$")


@dataclass
class CostPreview:
    people: int
    types: list[str]
    verified: bool
    per_person_max: float
    worst_case: float  # every identifier matches
    best_case: float = 0.0  # nobody matches: unmatched identifiers are free
    skipped: list[str] = field(default_factory=list)  # duplicates or invalid URLs that were dropped
    spends_credits: bool = False  # a preview never calls the API

    def as_dict(self) -> dict:
        return asdict(self)


def clean_types(types: list[str] | tuple[str, ...] | None) -> list[str]:
    chosen = list(dict.fromkeys(types or DEFAULT_TYPES))
    bad = [t for t in chosen if t not in CONTACT_PRICES]
    if bad or not chosen:
        raise ValueError(f"contact types must be some of {sorted(CONTACT_PRICES)}")
    return chosen


def clean_urls(urls: list[str]) -> tuple[list[str], list[str]]:
    keep, skipped = [], []
    for u in urls or []:
        u = u.strip() if isinstance(u, str) else ""
        if _URL.match(u) and u not in keep:
            keep.append(u)
        else:
            skipped.append(u)
    return keep[:MAX_PEOPLE], skipped + keep[MAX_PEOPLE:]


def per_person(types: list[str], verified: bool) -> float:
    cost = sum(CONTACT_PRICES[t] for t in types)
    if verified and "business_emails" in types:
        cost += VERIFIED_ADDON
    return round(cost, 2)


def preview(profile_urls: list[str], types: list[str] | None = None, verified: bool = False) -> CostPreview:
    kinds = clean_types(types)
    urls, skipped = clean_urls(profile_urls)
    each = per_person(kinds, verified)
    return CostPreview(people=len(urls), types=kinds, verified=verified, per_person_max=each,
                       worst_case=round(each * len(urls), 2), skipped=skipped)


def _emails(values) -> list[dict]:
    return [{"email": cd.text_field(e.get("email"), 254), "status": cd.text_field(e.get("status"), 40)}
            for e in (values if isinstance(values, list) else [])[:10] if isinstance(e, dict)]


def _phone(value):
    return cd.text_field(value, 40) if isinstance(value, (str, int)) and not isinstance(value, bool) else _http.clean_tree(value, 80)


def parse(rows: list[dict]) -> list[dict]:
    """One flat record per identifier. A match without the requested data is reported as such, never filled in.
    Only the contact fields asked for are kept, each cleaned and bounded: this is outside data."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        person = ((row.get("matches") or [{}])[0] or {}).get("person_data") or {}
        contact = person.get("contact") or {}
        phones = contact.get("phone_numbers")
        out.append({
            "profile_url": cd.text_field(row.get("matched_on"), 500),
            "match_status": cd.text_field(row.get("match_status"), 40) or ("matched" if row.get("matches") else "not_found"),
            "business_emails": _emails(contact.get("business_emails")),
            "personal_emails": _emails(contact.get("personal_emails")),
            "phone_numbers": [_phone(p) for p in (phones if isinstance(phones, list) else [])[:10]],
        })
    return out


def enrich(client: cd.CrustdataClient, profile_urls: list[str], *, approved_credits: float | None, types: list[str] | None = None,
           verified: bool = False) -> dict:
    """Spend only what was approved. The approval must cover the worst case, so it is refused *before* any request."""
    plan = preview(profile_urls, types, verified)
    if plan.people == 0:
        raise cd.IntegrationError("no valid LinkedIn profile URLs to enrich")
    if approved_credits is None or approved_credits < plan.worst_case:
        raise cd.CreditBudgetExceeded(
            f"Enriching {plan.people} people costs up to {plan.worst_case:g} credits; approve at least that to proceed "
            f"(approved: {approved_credits if approved_credits is not None else 'none'}). Nothing was spent.")
    urls, _ = clean_urls(profile_urls)
    before = client.credits_used
    rows = client.person_contact_enrich(profile_urls=urls, fields=[f"contact.{t}" for t in plan.types], verified=verified)
    spent = round(client.credits_used - before, 4)
    records = parse(rows)
    estimated = spent <= 0 and any(r["match_status"] == "matched" for r in records)
    matched = sum(1 for r in records if r["match_status"] == "matched")
    if estimated:  # the API did not report usage: assume the worst case for the matched people
        spent = round(matched * plan.per_person_max, 2)
    return {"preview": plan.as_dict(), "contacts": records, "matched": matched, "credits_used": spent, "credits_estimated": estimated}
