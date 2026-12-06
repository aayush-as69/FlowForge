"""10 AI startups headquartered in San Francisco that raised a Series A in the last 12 months.

    cd backend && python scripts/sf_ai_series_a.py                 # needs CRUSTDATA_API_KEY; prints a table
    cd backend && python scripts/sf_ai_series_a.py --dry-run       # prints the exact requests and the credit estimate
    options: --json out.json  --max-credits 30  --months 12  --city "San Francisco"

Nothing is written to the database and the key is only read from the environment."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.integrations.crustdata import CrustdataClient, configured  # noqa: E402
from app.integrations.errors import IntegrationError  # noqa: E402
from app.services import crustdata_leads as leads  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--city", default="San Francisco")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--max-credits", type=float, default=30.0)
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--dry-run", action="store_true")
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
