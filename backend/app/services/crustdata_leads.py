"""Find AI startups in a city that raised a given round recently, with round size, headcount and founders' LinkedIn.

Search first (about 0.03 credits per result), then enrich only the companies that survive filtering (2 credits each,
for the ``people`` section only). All field names and operators come from the Crustdata 2025-11-01 reference:
dates are ``YYYY-MM-DD`` and ranged with ``=>`` / ``=<``, round types are lowercase with underscores (``series_a``).

Everything read back is outside data: each ``Lead`` and ``Founder`` field is projected from the response, strings are
cleaned and capped with a marker, numbers must be numbers and URLs must be plain http(s), so nothing else in a
Crustdata record reaches the workflow, the UI or a prompt."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from app.integrations.crustdata import (
    CreditBudgetExceeded, CrustdataClient, Filter, and_, cond, id_field, number_field, text_field, url_field,
)

SEARCH_FIELDS = ["crustdata_company_id", "basic_info.name", "basic_info.primary_domain", "locations.headquarters",
                 "locations.city", "funding.last_round_type", "funding.last_round_amount_usd",
                 "funding.last_fundraise_date", "headcount.total"]
AI_CATEGORY_QUERIES = ["Artificial Intelligence", "Machine Learning", "Generative AI"]
SEARCH_CREDITS, ENRICH_CREDITS = 0.03, 2.0


@dataclass
class Founder:
    name: str | None
    title: str | None
    linkedin_url: str | None


@dataclass
class Lead:
    company_id: int | None
    name: str | None
    domain: str | None
    headquarters: str | None
    round_type: str | None
    round_amount_usd: float | None
    round_date: str | None
    headcount: int | None
    founders: list[Founder] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def resolve_categories(client: CrustdataClient, queries: list[str] = AI_CATEGORY_QUERIES) -> list[str]:
    """The exact stored category strings for our wording, so the filter matches how Crustdata spells them."""
    found: list[str] = []
    for q in queries:
        suggestions = client.company_autocomplete("taxonomy.categories", q, limit=10)
        exact = [s for s in suggestions if s.lower() == q.lower()]
        for value in exact or suggestions[:1]:
            if value not in found:
                found.append(value)
    return found


def location_strategies(city: str, country: str, state_abbr: str) -> list[tuple[str, Filter]]:
    """Tried in order until one returns rows: an exact city match, then a 15 km radius around the city's headquarters string."""
    return [("city", cond("locations.city", "=", city)),
            ("radius", cond("locations.headquarters", "geo_distance",
                            {"location": f"{city}, {state_abbr}", "distance": 15, "unit": "km"}))]


def company_filters(*, location: Filter, categories: list[str], round_type: str, since: date, country: str) -> Filter:
    return and_(cond("locations.country", "in", [country]), location, cond("taxonomy.categories", "in", categories),
                cond("funding.last_round_type", "in", [round_type]), cond("funding.last_fundraise_date", "=>", since.isoformat()))


def _get(d: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(d, dict):
            return None
        d = d.get(part)
    return d


def to_lead(company: dict) -> Lead:
    """Search responses may be nested (``basic_info.name``) or flat; read either."""
    pick = lambda p: _get(company, p) if _get(company, p) is not None else company.get(p)  # noqa: E731
    headcount = number_field(pick("headcount.total"))
    return Lead(company_id=id_field(pick("crustdata_company_id")), name=text_field(pick("basic_info.name")),
                domain=text_field(pick("basic_info.primary_domain"), 120), headquarters=text_field(pick("locations.headquarters")),
                round_type=text_field(pick("funding.last_round_type"), 40),
                round_amount_usd=number_field(pick("funding.last_round_amount_usd")), round_date=text_field(pick("funding.last_fundraise_date"), 32),
                headcount=int(headcount) if headcount is not None else None)


def founder(name: Any, title: Any, url: Any) -> Founder:
    return Founder(name=text_field(name, 120), title=text_field(title, 160), linkedin_url=url_field(url))


def in_city(company: dict, city: str) -> bool:
    """Guard against the radius fallback pulling in neighbouring cities: the stored HQ or city must name the city."""
    text = f"{_get(company, 'locations.headquarters') or company.get('locations.headquarters') or ''} " \
           f"{_get(company, 'locations.city') or company.get('locations.city') or ''}"
    return city.lower() in text.lower()


def founders_from_enrich(matches: list[dict]) -> dict[int, list[Founder]]:
    """``people.founders[]`` are person profiles: the name is under basic_profile, the URL under social_handles."""
    out: dict[int, list[Founder]] = {}
    for row in matches or []:
        for m in row.get("matches", []):
            data = m.get("company_data") or {}
            cid = id_field(data.get("crustdata_company_id"))
            founders = []
            for p in (_get(data, "people.founders") or [])[:10]:
                founders.append(founder(_get(p, "basic_profile.name") or _get(p, "professional_network.name"),
                                        _get(p, "basic_profile.current_title") or _get(p, "professional_network.current_title"),
                                        _get(p, "social_handles.professional_network_identifier.profile_url")))
            if cid is not None:
                out[cid] = founders
    return out


def estimate_credits(search_limit: int, companies: int) -> float:
    return round(search_limit * SEARCH_CREDITS + companies * ENRICH_CREDITS, 2)


def plan_requests(*, city: str = "San Francisco", state_abbr: str = "CA", country: str = "USA", round_type: str = "series_a",
                  months: int = 12, search_limit: int = 25, categories: list[str] | None = None, today: date | None = None) -> dict:
    """The request bodies this task will send, for a dry run when no key is set."""
    since = (today or date.today()) - timedelta(days=round(months * 365 / 12))
    cats = categories or AI_CATEGORY_QUERIES
    name, loc = location_strategies(city, country, state_abbr)[0]
    return {"autocomplete": [{"field": "taxonomy.categories", "query": q, "limit": 10} for q in AI_CATEGORY_QUERIES],
            "company_search": {"filters": company_filters(location=loc, categories=cats, round_type=round_type, since=since, country=country),
                               "fields": SEARCH_FIELDS, "sorts": [{"field": "funding.last_fundraise_date", "order": "desc"}], "limit": search_limit},
            "company_enrich": {"crustdata_company_ids": ["<ids from search>"], "fields": ["people"]},
            "estimated_credits_max": estimate_credits(search_limit, 10)}


def find_leads(client: CrustdataClient, *, want: int = 10, city: str = "San Francisco", state_abbr: str = "CA",
               country: str = "USA", round_type: str = "series_a", months: int = 12, search_limit: int = 25,
               max_credits: float = 30.0, person_fallback: bool = True, today: date | None = None,
               category_queries: list[str] | None = None) -> list[Lead]:
    since = (today or date.today()) - timedelta(days=round(months * 365 / 12))
    worst_search = round(search_limit * SEARCH_CREDITS, 2)
    if client.credits_used + worst_search > max_credits:  # decided before any call is made
        raise CreditBudgetExceeded(f"A search of up to {search_limit} companies can cost {worst_search:g} credits, over the {max_credits:g}-credit budget.")
    categories = resolve_categories(client, category_queries or AI_CATEGORY_QUERIES)
    if not categories:
        raise RuntimeError("Crustdata returned no AI category values to filter on")
    companies: list[dict] = []
    for _label, loc in location_strategies(city, country, state_abbr):
        res = client.company_search(
            filters=company_filters(location=loc, categories=categories, round_type=round_type, since=since, country=country),
            fields=SEARCH_FIELDS, sorts=[{"field": "funding.last_fundraise_date", "order": "desc"}], limit=search_limit)
        companies = [c for c in res.get("companies", []) if in_city(c, city)]
        if companies:
            break
    leads = [to_lead(c) for c in companies[:want]]
    ids = [l.company_id for l in leads if l.company_id is not None]
    if not ids:
        return leads
    if client.credits_used + ENRICH_CREDITS * len(ids) > max_credits:
        raise CreditBudgetExceeded(f"Enriching {len(ids)} companies would pass the {max_credits:g}-credit budget "
                                   f"({client.credits_used:g} used so far). Raise the budget to continue.")
    founders = founders_from_enrich(client.company_enrich(company_ids=ids, fields=["people"]))
    for lead in leads:
        lead.founders = [f for f in founders.get(lead.company_id, []) if f.name or f.linkedin_url]
        if person_fallback and lead.company_id is not None and not any(f.linkedin_url for f in lead.founders):
            lead.founders = _founders_by_search(client, lead.company_id) or lead.founders
    return leads


def _founders_by_search(client: CrustdataClient, company_id: int) -> list[Founder]:
    """Fallback when enrichment has no founder profile: current "Owner / Partner" people (where Crustdata indexes founders, but also partners and owners) at that company (0.03 credits each)."""
    res = client.person_search(
        filters=and_(cond("experience.employment_details.current.company_id", "=", company_id),
                     cond("experience.employment_details.current.seniority_level", "=", "Owner / Partner")),
        fields=["basic_profile.name", "basic_profile.current_title", "social_handles.professional_network_identifier.profile_url"],
        limit=5)
    return [founder(_get(p, "basic_profile.name"), _get(p, "basic_profile.current_title"),
                    _get(p, "social_handles.professional_network_identifier.profile_url")) for p in res.get("profiles", [])[:5]]


def table(leads: list[Lead]) -> str:
    def money(v):
        return "—" if v is None else f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v:,.0f}"

    rows = [("#", "Company", "HQ", "Round", "Size", "Date", "Headcount", "Founders (LinkedIn)")]
    for i, l in enumerate(leads, 1):
        f = "; ".join(f"{x.name or '?'} {x.linkedin_url or '(no URL)'}" for x in l.founders) or "—"
        rows.append((str(i), l.name or "?", l.headquarters or "—", l.round_type or "—", money(l.round_amount_usd),
                     l.round_date or "—", "—" if l.headcount is None else str(l.headcount), f))
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    fmt = lambda r: "  ".join(v.ljust(widths[c]) for c, v in enumerate(r))  # noqa: E731
    return "\n".join([fmt(rows[0]), "  ".join("-" * w for w in widths), *(fmt(r) for r in rows[1:])])
