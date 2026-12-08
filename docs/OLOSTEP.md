# Olostep integration (Market Intelligence)

FlowForge uses [Olostep](https://olostep.com) so the procurement agent can check a vendor's quote against the open web
before a purchase order is issued. The integration key is `market_intel`; the tools are `market.research_price` and
`market.vendor_signals`, both under the read-only scope `market:read`.

> **The rule that shapes everything:** the AI gathers evidence, deterministic code decides. A model's answer is only a
> claim. A price is used only if a page it cites was opened and actually contains the number.

## Turning it on

| Setting | Default | Meaning |
|---|---|---|
| `OLOSTEP_API_KEY` | empty | Empty keeps the adapter **simulated**. Set it to go live. The key is read on the server only and never sent to the browser |
| `OLOSTEP_BASE_URL` | `https://api.olostep.com` | API endpoint |
| `OLOSTEP_TIMEOUT` | `45` | Per-request timeout in seconds. Research tasks take roughly 3 to 30 s |
| `MARKET_TOLERANCE_PCT` | `25` | How far above the researched typical price the vendor's unit price may be before it is flagged. A price that far below is recorded, not flagged |

The Integrations page shows `market_intel` as **live** or **mock**, with a latency from a cheap authenticated check
(`GET /user/credits/info`). Without a key the check does not call Olostep.

## Where it runs

`market_check` is a step in the procurement workflow, after vendors are compared and before the decision:

```
vendor comparison ──► market_check ──► decision (Level 1 / 2 / 3) ──► approval ──► purchase order …
                        │  market.research_price   (what does one unit cost on the market?)
                        │  market.vendor_signals   (is the vendor's public reputation a concern?)
                        └─ market_benchmark.assess (deterministic verdict)
```

## What it calls

| Olostep endpoint | Used for |
|---|---|
| `POST /v1/answers` | A research task that searches and browses, answered as structured JSON with cited `sources`. One task for the price, one for the vendor |
| `POST /v1/scrapes` | Opens a cited page as markdown, so the claimed figures can be checked against the page text |
| `GET /user/credits/info` | Health check |

Implementation: `backend/app/integrations/olostep.py` (client and parsers), `MarketIntelAdapter` in
`backend/app/integrations/adapters.py`, `backend/app/services/market_benchmark.py` (the verdict) and the `market_check`
step in `backend/app/workflows/procurement.py`.

## How a price is trusted

1. Olostep is asked for the low, typical and high unit price in INR, as plain numbers.
2. Up to three cited pages are scraped. A figure counts as supported only if the page text contains it
   (`price_in_text`). Ambiguous amounts such as ranges, or text that mixes in other numbers, are rejected by `parse_amount`.
3. The result is `verified` only if the **typical** price is supported. Unsupported figures are discarded, and the notes say so.
4. `market_benchmark.assess` compares the vendor's unit price with the verified typical price:

| Verdict | When | Raises a flag? |
|---|---|---|
| `in_line` | within `MARKET_TOLERANCE_PCT` of the market price | no |
| `above_market` | more than the tolerance above | **yes** (live evidence only) |
| `below_market` | more than the tolerance below | no, but the reason is recorded |
| `unverified` | no verified market price | no |

Negative public signals (`sentiment = negative` with at least one risk flag) also raise a flag.

A flag adds the `market_evidence` rule to the decision engine, which lifts the request to **Level 2 review**. The approver
sees the figures and the sources. It never blocks a request on its own and never lowers a decision level.

## Safety properties

- **Simulated evidence can never change an outcome.** Without a key, the adapter builds a market range from the
  organisation's own vendor catalogue and labels it `simulated`; `assess` only flags when the delivery is `olostep`.
- **Best effort.** If Olostep times out or is unavailable (`INTEGRATION_TIMEOUT`, `INTEGRATION_UNAVAILABLE`), the step is
  `skipped`, `market.status` becomes `unavailable`, and the workflow carries on without external evidence.
- **Read-only, allow-listed and audited.** Both tools sit behind the step allow-list and the `market:read` scope, run through
  the idempotency ledger (a retry reuses the stored result) and write `tool.market.*` and `market.benchmarked` audit events
  with the verdict and the sources.
- **No secrets in logs.** The key is only sent in the `Authorization` header of server-side requests.

## Testing

`backend/tests/test_olostep_market.py` covers parsing, source cleaning, amount parsing, the benchmark verdicts, the live
path with a fake client, the simulated path, and the end-to-end effect on the workflow. No test calls the network.
