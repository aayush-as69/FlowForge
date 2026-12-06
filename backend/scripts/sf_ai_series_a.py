"""10 AI startups headquartered in San Francisco that raised a Series A in the last 12 months.

    cd backend && python scripts/sf_ai_series_a.py                 # needs CRUSTDATA_API_KEY; prints a table
    cd backend && python scripts/sf_ai_series_a.py --dry-run       # prints the exact requests and the credit estimate
    options: --json out.json  --max-credits 30  --months 12  --city "San Francisco"
    cd backend && python scripts/sf_ai_series_a.py --hiring        # also ranks them by recent job postings (counts only)
    cd backend && python scripts/sf_ai_series_a.py --contacts      # also prices founder contact enrichment (spends nothing)
    cd backend && python scripts/sf_ai_series_a.py --contacts --approve-credits 12   # fetch it, if 12 covers the worst case

Nothing is written to the database and the key is only read from the environment."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.integrations.crustdata import CrustdataClient, configured  # noqa: E402
from app.integrations.errors import IntegrationError  # noqa: E402
from app.services import crustdata_contacts as contacts  # noqa: E402
from app.services import crustdata_hiring as hiring  # noqa: E402
from app.services import crustdata_leads as leads  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--city", default="San Francisco")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--max-credits", type=float, default=30.0)
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--hiring", action="store_true", help="rank the companies by job postings in the last --hiring-days days")
    ap.add_argument("--hiring-days", type=int, default=30)
    ap.add_argument("--contacts", action="store_true", help="show the cost of founders' work emails (nothing is spent)")
    ap.add_argument("--approve-credits", type=float, help="spend up to this many credits on contact enrichment")
    ap.add_argument("--contact-types", default="business_emails", help="comma list of business_emails, personal_emails, phone_numbers")
    ap.add_argument("--verified", action="store_true", help="only deliverable business emails (+0.5 per person)")
    a = ap.parse_args()
    if a.dry_run or not configured():
        if not a.dry_run:
            print("CRUSTDATA_API_KEY is not set, so nothing was called. These are the requests that would be sent:\n", file=sys.stderr)
        print(json.dumps(leads.plan_requests(city=a.city, months=a.months), indent=2))
        return 0 if a.dry_run else 2
    try:
        found = leads.find_leads(CrustdataClient(), want=a.count, city=a.city, months=a.months, max_credits=a.max_credits)
    except (IntegrationError, RuntimeError) as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    print(leads.table(found))
    if a.json_path:
        Path(a.json_path).write_text(json.dumps([l.as_dict() for l in found], indent=2))
    if a.hiring:
        client = CrustdataClient()
        try:
            res = hiring.rank_by_hiring(client, {l.company_id: l.name for l in found if l.company_id}, days=a.hiring_days)
        except (IntegrationError, RuntimeError) as exc:
            print(f"Failed: {exc}", file=sys.stderr)
            return 1
        print(f"\nHiring activity (listings added in the last {res['window_days']} days vs the {res['window_days']} before):")
        print(hiring.table(res["ranking"]))
        print(f"({res['notes']} Credits used: {res['credits_used']:g}.)")
    if a.contacts:
        urls = [f.linkedin_url for lead in found for f in lead.founders if f.linkedin_url]
        kinds = [t.strip() for t in a.contact_types.split(",") if t.strip()]
        try:
            plan = contacts.preview(urls, kinds, a.verified)
        except ValueError as exc:
            print(f"Failed: {exc}", file=sys.stderr)
            return 1
        print(f"\nContact enrichment: {plan.people} founders x {plan.per_person_max:g} credits = up to {plan.worst_case:g} credits "
              f"(unmatched people are free). Nothing has been spent on this yet.")
        if a.approve_credits is None:
            print(f"Re-run with --approve-credits {plan.worst_case:g} (or more) to fetch it.")
            return 0
        try:
            result = contacts.enrich(CrustdataClient(), urls, approved_credits=a.approve_credits, types=kinds, verified=a.verified)
        except (IntegrationError, RuntimeError) as exc:
            print(f"Failed: {exc}", file=sys.stderr)
            return 1
        for c in result["contacts"]:
            emails = ", ".join(e["email"] for e in c["business_emails"]) or "-"
            print(f"{c['profile_url']}  {c['match_status']}  {emails}")
        print(f"Spent {result['credits_used']:g} credits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
