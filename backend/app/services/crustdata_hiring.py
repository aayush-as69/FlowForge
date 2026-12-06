"""Rank companies by hiring activity from Crustdata's job listings (``/job/search``).

One ``group_by`` aggregation on the company id with ``limit: 0`` counts the listings added in a window for up to 500
companies at once and returns no listing rows. Crustdata bills job search per *result returned* (0.03), so a count-only
request returns nothing to bill; ``client.credits_used`` (from ``X-Credits-Used``) stays the source of truth.
Each company is counted over the latest window and the window before it, so the ranking shows momentum, not only size.

Coverage caveat: listings come from the portals Crustdata indexes (LinkedIn jobs). A count of 0 means *no indexed
postings*, not proof that a company is not hiring."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta

from app.integrations import crustdata as cd

COMPANY_ID = "company.basic_info.company_id"
DATE_ADDED = "metadata.date_added"
MAX_COMPANIES_PER_REQUEST = 500  # the documented group_by bucket cap


@dataclass
class Hiring:
    company_id: int | None
    name: str | None
    recent: int  # listings added in the latest window
    prior: int  # listings added in the window before it
    change: int
    trend: str  # "up" | "down" | "flat" | "new" | "none"

    def as_dict(self) -> dict:
        return asdict(self)


def window_filter(company_ids: list[int], start: date, end: date, category: str | None = None) -> cd.Group:
    conditions: list[cd.Filter] = [cd.cond(COMPANY_ID, "in", company_ids),
                                   cd.cond(DATE_ADDED, "=>", start.isoformat()),
                                   cd.cond(DATE_ADDED, "<", end.isoformat())]
    if category:
        conditions.append(cd.cond("job_details.category", "=", category))
    return cd.and_(*conditions)


def count_request(company_ids: list[int], start: date, end: date, category: str | None = None) -> dict:
    """The exact body sent: no listing rows are requested, only per-company counts."""
    return {"filters": window_filter(company_ids, start, end, category), "limit": 0,
            "aggregations": [{"type": "group_by", "field": COMPANY_ID, "size": len(company_ids)}]}


def clean_ids(company_ids: list) -> list[int]:
    ids = []
    for c in company_ids or []:
        if isinstance(c, bool) or not isinstance(c, (int, str)) or not str(c).strip().lstrip("-").isdigit():
            continue
        if int(c) > 0 and int(c) not in ids:
            ids.append(int(c))
    return ids


def counts(client: cd.CrustdataClient, company_ids: list[int], start: date, end: date, category: str | None = None) -> dict[int, int]:
    out: dict[int, int] = {}
    for i in range(0, len(company_ids), MAX_COMPANIES_PER_REQUEST):
        chunk = company_ids[i:i + MAX_COMPANIES_PER_REQUEST]
        body = count_request(chunk, start, end, category)
        res = client.job_search(filters=body["filters"], limit=0, aggregations=body["aggregations"])
        for agg in res.get("aggregations") or []:
            if agg.get("type") != "group_by":
                continue
            for bucket in agg.get("buckets") or []:
                try:
                    out[int(bucket["key"])] = int(bucket.get("count") or 0)
                except (KeyError, TypeError, ValueError):
                    continue
    return out


def trend_of(recent: int, prior: int) -> str:
    if recent == 0 and prior == 0:
        return "none"
    if prior == 0:
        return "new"
    return "up" if recent > prior else "down" if recent < prior else "flat"


def rank(names: dict[int, str | None], recent: dict[int, int], prior: dict[int, int]) -> list[Hiring]:
    rows = [Hiring(cid, names.get(cid), recent.get(cid, 0), prior.get(cid, 0), recent.get(cid, 0) - prior.get(cid, 0),
                   trend_of(recent.get(cid, 0), prior.get(cid, 0))) for cid in names]
    return sorted(rows, key=lambda h: (-h.recent, -h.change, (h.name or "").lower()))


def rank_by_hiring(client: cd.CrustdataClient, names: dict[int, str | None], *, days: int = 30, category: str | None = None,
                   today: date | None = None, max_credits: float | None = None) -> dict:
    """``names`` maps Crustdata company id to a display name. Two count-only requests per 500 companies."""
    ids = clean_ids(list(names))
    if not ids:
        raise cd.IntegrationError("rank_by_hiring needs at least one Crustdata company id")
    days = max(1, min(int(days), 180))
    end = (today or date.today()) + timedelta(days=1)  # `<` end, so today's listings are included
    mid, start = end - timedelta(days=days), end - timedelta(days=2 * days)
    before = client.credits_used
    recent = counts(client, ids, mid, end, category)
    if max_credits is not None and client.credits_used - before > max_credits:
        raise cd.CreditBudgetExceeded(f"Hiring counts used {client.credits_used - before:g} credits, over the {max_credits:g} ceiling; stopped.")
    prior = counts(client, ids, start, mid, category)
    ranked = rank({i: names.get(i) for i in ids}, recent, prior)
    return {"window_days": days, "recent_window": [mid.isoformat(), end.isoformat()], "prior_window": [start.isoformat(), mid.isoformat()],
            "category": category, "ranking": [h.as_dict() for h in ranked], "credits_used": round(client.credits_used - before, 4),
            "notes": "Counts are listings Crustdata indexed in each window; 0 means none indexed, not that the company is not hiring."}


def table(ranking: list[dict]) -> str:
    rows = [("#", "Company", "Latest", "Before", "Change", "Trend")]
    for i, h in enumerate(ranking, 1):
        rows.append((str(i), h["name"] or str(h["company_id"]), str(h["recent"]), str(h["prior"]), f"{h['change']:+d}", h["trend"]))
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    fmt = lambda r: "  ".join(v.ljust(widths[c]) for c, v in enumerate(r))  # noqa: E731
    return "\n".join([fmt(rows[0]), "  ".join("-" * w for w in widths), *(fmt(r) for r in rows[1:])])
