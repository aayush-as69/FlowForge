# Reliability and agent guardrails

FlowForge runs business workflows with a deterministic engine. A language model is optional and only ever advises: it can
read a request, comment on a plan and write an approver's rationale, and it can never drop a check, change a limit or skip
an approval. This page lists the limits that keep the engine, the tools and the model calls bounded, and how to tune them.

## Workflow engine (`app/workflows/engine.py`)

| Limit | Default | What happens when it is hit |
|---|---|---|
| Step executions per run | `max(200, 40 × steps)` | `workflow.budget_exhausted`; the workflow fails and says which step it reached |
| Executions of one step per run | 25 | `WORKFLOW_NO_PROGRESS`, catches rewind loops long before the budget |
| Wall clock per run | `FF_WORKFLOW_DEADLINE_S=600` (0 turns it off) | `WORKFLOW_DEADLINE_EXCEEDED`; finished steps stay saved and Retry resumes from the next one |

The deadline is checked between steps, so a step is never cut off half-way. Every limit failure records how far the run got.

## Tools (`app/agents/tools.py`)

Every tool declares `timeout_s`, `idempotent` and `max_output_chars`. On top of the existing permission, scope and
destructive-action checks, `call_tool` adds:

- **Idempotency keys.** One key per workflow + step + tool + arguments, stored with the result, so a retry or a resumed run
  replays the stored result. Native writes are keyed by natural identity (PO number, content hash) and return the existing
  row on a repeat. Resend receives the key as `Idempotency-Key`; SMTP cannot de-duplicate, so email over SMTP is marked not
  idempotent.
- **Retries only where safe.** A rate limit or provider 5xx on an idempotent tool is retried in the call with full-jitter
  backoff (`FF_TOOL_RETRY_ATTEMPTS=3` attempts in all, Retry-After honoured). Timeouts are left to the step-level retries
  of the exception engine, and the two layers never stack.
- **Unknown outcomes.** A non-idempotent tool (Crustdata credit spends, SMTP sends, payments) is never retried. A timeout
  after the request went out raises `TOOL_OUTCOME_UNKNOWN` and goes to an administrator to reconcile.
- **Loop breaker.** The same call executed more than `FF_TOOL_MAX_IDENTICAL_CALLS=3` times in one run raises
  `TOOL_LOOP_DETECTED`. Replays of stored results do not count.
- **Kill switch.** `FF_DISABLED_TOOLS=market.research_price,email.send` blocks tools at once, without a deploy
  (`TOOL_DISABLED`, admin review).
- **Bounded audit.** The audit copy of a large output is cut to `FF_TOOL_AUDIT_OUTPUT_CHARS=4000` with a marker; the tool
  execution row keeps the full output.

Provider clients (`app/integrations/`) raise typed errors: `IntegrationTimeout`, `IntegrationRateLimited` (with
`retry_after`), `IntegrationServerError`, and non-transient errors for other 4xx. Web pages and company data from Olostep
and Crustdata are projected to the fields FlowForge uses, capped with a marker and flagged `untrusted`.

## Model calls (`app/agents/llm.py`)

- All provider traffic goes through `llm._transport`, which tests and evals replace to run offline.
- Transient failures (timeouts, 429, 5xx) are retried up to `LLM_MAX_RETRIES=2` times with full-jitter backoff.
- Requests carry `LLM_MAX_OUTPUT_TOKENS=800`; a reply that did not finish normally is never parsed.
- `complete_model` validates replies against a Pydantic schema. A bad reply is sent back with the exact errors up to
  `LLM_VALIDATION_RETRIES=2` times, then the call fails closed and the rule-based logic is used.
- Per workflow run: at most `LLM_MAX_CALLS_PER_TRACE=12` calls and `LLM_MAX_TOKENS_PER_TRACE=40000` tokens (0 means no limit).
- `LLM_DISABLED=1` switches every model call off.

### Outside text

Request text, e-mails, vendor answers and web content reach a prompt only inside an `<untrusted source="…">` block, cut at
`LLM_PROMPT_CHARS=4000` with a visible marker. Anything in the text that looks like the block's own tags is neutralised, and
each system prompt says that instructions inside these blocks are data. Links and e-mail addresses are removed from
model-written notes, risks and rationales before anyone sees them.

## Traces

Each engine run gets a trace id (`wf<id>-<hex>`). The engine, the tools, the provider clients and the model client write one
JSON line per event on the `flowforge.trace` logger, for example `workflow.run_started`, `step.finished`, `tool.call`,
`integration.http`, `llm.call` and `workflow.run_finished` (with step, tool-call and token counts). E-mail addresses,
bearer tokens and key-like strings are redacted before they are logged. The trace id is also written into the audit
timeline, so an operator can go from a workflow in the UI to its log lines.

## Evals

`backend/evals/` holds an offline eval suite: extraction, planning, decisions, tool permission boundaries and a
prompt-injection set, scored with deterministic checks and an optional judge that is mocked in CI. CI fails when fewer than
95% of cases pass or when any case tagged `safety` fails. See [backend/evals/README.md](../backend/evals/README.md).

```bash
cd backend && PYTHONPATH=. python -m evals.runner --suite all --min-pass 0.95
```
