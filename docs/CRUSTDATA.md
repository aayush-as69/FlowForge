# Crustdata integration (company, people and hiring data)

FlowForge uses [Crustdata](https://docs.crustdata.com) (API version `2025-11-01`) to find companies and people for
research and outreach tasks. It is built as a typed client, a few small services and four agent tools, all behind explicit
credit budgets. The integration key is `people_data`.

## Turning it on

| Setting | Default | Meaning |
|---|---|---|
| `CRUSTDATA_API_KEY` | empty | Empty keeps the tools **simulated**: they return an empty, labelled result and spend nothing. The key is read from the environment only. Never commit it |
| `CRUSTDATA_BASE_URL` | `https://api.crustdata.com` | API endpoint |
| `CRUSTDATA_TIMEOUT` | `60` | Per-request timeout in seconds |
| `CRUSTDATA_MAX_CREDITS_PER_CALL` | `10` | Ceiling for one tool call |
| `CRUSTDATA_DAILY_CREDITS` | `100` | The organisation's rolling 24-hour budget |

## The pieces

| File | Role |
|---|---|
| `backend/app/integrations/crustdata.py` | `CrustdataClient`: `company_search`, `company_autocomplete`, `company_enrich`, `person_search`, `person_enrich`, `person_contact_enrich`, `job_search`. Filter helpers `and_`, `or_`, `cond` and `paginate` |
| `backend/app/services/crustdata_leads.py` | Find companies by city, funding round and recency, enrich them with founders |
| `backend/app/services/crustdata_contacts.py` | Contact enrichment with a cost preview |
| `backend/app/services/crustdata_hiring.py` | Rank companies by job-posting activity |
| `PeopleDataAdapter` in `adapters.py` | Budget checks and the tool entry points |
| `backend/scripts/sf_ai_series_a.py` | A command-line script for the first use case |

## The client

- **Auth and version** headers are set on every request (`Authorization: Bearer`, `x-api-version: 2025-11-01`).
- **Retries.** `429` and `500/502/503/504` are retried up to 4 times. The wait is `Retry-After`, else `X-RateLimit-Reset`,
  else exponential backoff with jitter. Timeouts are retried the same way.
- **Credits.** Each response's `X-Credits-Used` header is added to `client.credits_used`, which is the source of truth for spend.
- **Errors.** `401`, `402`, `403` and exhausted retries become `IntegrationUnavailable`; other `4xx` become `IntegrationError`
  with Crustdata's description. The tool layer turns both into a normal workflow exception.
- Filter conditions use Crustdata's own operators (`=`, `in`, `=>`, `=<`, `(.)`, `geo_distance`, …). `>=` and `<=` are not supported.

## Agent tools

| Tool | Scope | What it does | Spends credits? |
|---|---|---|---|
| `crustdata.find_companies` | `people_data:read` | Companies by HQ city, round type and recency, with round size, headcount and founders' LinkedIn URLs | yes, budgeted |
| `crustdata.preview_contact_cost` | `people_data:read` | Worst-case price of enriching chosen people. Calls nothing | no |
| `crustdata.enrich_contacts` | `people_data:contacts` | Work email, personal email or phone for chosen people | yes, needs `approved_credits` |
| `crustdata.rank_by_hiring` | `people_data:read` | Ranks companies by job listings added in the latest window against the window before it | counts only |

None of these scopes is granted to the procurement agent. A workflow has to grant them, and a step has to list the tool
in its allowed tools, before the call is allowed. Every call is idempotent (an identical call replays the stored result and
spends nothing) and writes a `tool.crustdata.*` audit event that records `credits_used`.

## The Company Sourcing function

**Functions → Company Sourcing** is the place in the product that calls Crustdata. Type a request such as
*"AI startups in San Francisco that raised a Series A in the last 12 months"* and start it. The run shows up under
Workflows with a **Find companies** step, a `tool.crustdata.find_companies` audit event, and a call count on the
Integrations page.

- Code: `backend/app/workflows/sourcing.py`. The agent holds only `people_data:read`, and only that step lists the tool.
- Starting a run needs `workflows:operate` (manager or admin). The request must name a supported city, or it is refused
  before anything is spent.
- A run asks for only as many companies as fit `CRUSTDATA_MAX_CREDITS_PER_CALL` (4 at the default of 10).

## Credit budgets

Two limits are checked **before** anything is spent:

1. **Per call**: `CRUSTDATA_MAX_CREDITS_PER_CALL`, further capped by the caller's `max_credits`.
2. **Daily**: `CRUSTDATA_DAILY_CREDITS` minus everything the organisation's `crustdata.*` calls spent in the last 24 hours.
   A call that would start with nothing left, or whose worst case exceeds what is left, is refused with
   `CREDIT_BUDGET_EXCEEDED`.

Inside a call, the lead finder refuses a search whose worst case could pass the ceiling, and stops before an enrichment
that would. Published prices used for estimates: search 0.03 per result, company enrich 2 per record, person contact enrich
1 (business email), 2 (personal email), 2 (phone) per matched person, plus 0.5 with `verified`. Unmatched records are free.
Your plan's prices can differ. Check `GET /account/endpoints`.

## Use case 1: AI startups with a recent Series A

`find_companies(city="San Francisco", round_type="series_a", months=12, want=10)`:

1. Resolve the AI category values with the autocomplete endpoint instead of guessing them.
2. Search by HQ location, funding round type and date range, newest first.
3. Enrich only the companies kept (`fields: ["people"]`) to read `people.founders`.
4. Return a table-ready list: company, HQ, round, amount, date, headcount, founders and their LinkedIn URLs.

From the command line:

```bash
cd backend
python scripts/sf_ai_series_a.py --dry-run             # show the exact requests and the credit estimate
python scripts/sf_ai_series_a.py                       # run it (needs CRUSTDATA_API_KEY)
python scripts/sf_ai_series_a.py --hiring              # also rank the results by recent job postings
python scripts/sf_ai_series_a.py --contacts            # also show what founders' work emails would cost
python scripts/sf_ai_series_a.py --contacts --approve-credits 12   # fetch them, if 12 covers the worst case
```

## Use case 2: contact enrichment with a cost preview

`preview_contact_cost` returns `people × price per person` as the worst case (every identifier matches), the day's remaining
budget, and whether the worst case fits. `enrich_contacts` then refuses to run unless `approved_credits` covers that worst
case **and** the daily budget has room. Only the requested contact types are fetched, a batch is at most 25 people, and
people with no match cost nothing.

## Use case 3: hiring activity

`rank_by_hiring` sends one `group_by` aggregation on `company.basic_info.company_id` with `limit: 0` per 500 companies and
per window, so no listing rows are returned. The result lists, per company, the listings added in the latest window
(default 30 days), the window before it, the change, and a trend of `up`, `down`, `flat`, `new` or `none`.
A count of 0 means Crustdata has no indexed postings, not that a company is not hiring.

## Testing

`test_crustdata.py` (client and lead flow against a mocked transport), `test_crustdata_tool.py` (scope, budgets, audit,
replay), `test_crustdata_contacts.py` and `test_crustdata_hiring.py`. No test calls the network or spends credits.
