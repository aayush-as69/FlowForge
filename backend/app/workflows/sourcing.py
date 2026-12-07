"""Company Sourcing: a plain-words request becomes a shortlist of recently funded companies from Crustdata.

The only step that leaves FlowForge is ``find_companies``. It is allowed exactly one tool, and the agent holds only the
read scope, so it cannot fetch anyone's contact details. Credits are bounded by the adapter's per-call and daily budgets."""
from __future__ import annotations

import re

from app.core.config import settings
from app.exceptions import engine as exception_engine
from app.exceptions.engine import ExceptionSpec
from app.services import crustdata_leads as leads
from app.workflows import engine as wf_engine
from app.workflows import registry
from app.workflows.types import StepContext, StepDef, StepResult, WorkflowDefinition

DEFINITION_KEY = "sourcing.standard"
FUNCTION_KEY = "sourcing"
TOOL = "crustdata.find_companies"
AGENT_SCOPES = frozenset({"people_data:read"})
EXAMPLE = "AI startups in San Francisco that raised a Series A in the last 12 months"

# spoken name -> (city as searched, state or region, ISO-3 country)
CITIES = {
    "san francisco": ("San Francisco", "CA", "USA"), "new york": ("New York", "NY", "USA"),
    "palo alto": ("Palo Alto", "CA", "USA"), "boston": ("Boston", "MA", "USA"), "seattle": ("Seattle", "WA", "USA"),
    "austin": ("Austin", "TX", "USA"), "los angeles": ("Los Angeles", "CA", "USA"),
    "bengaluru": ("Bengaluru", "KA", "IND"), "bangalore": ("Bengaluru", "KA", "IND"), "mumbai": ("Mumbai", "MH", "IND"),
    "delhi": ("Delhi", "DL", "IND"), "gurugram": ("Gurugram", "HR", "IND"), "noida": ("Noida", "UP", "IND"),
    "hyderabad": ("Hyderabad", "TG", "IND"), "pune": ("Pune", "MH", "IND"), "london": ("London", "England", "GBR"),
}
# word in the request -> category wording that Crustdata's autocomplete resolves to its stored value
INDUSTRIES = {"fintech": "FinTech", "cybersecurity": "Cyber Security", "healthcare": "Health Care", "saas": "SaaS"}
ROUNDS = re.compile(r"\b(pre[- ]seed|seed|series[- ][a-f])\b", re.I)

exception_engine.register(ExceptionSpec(
    "CREDIT_BUDGET_EXCEEDED", "integration", "The company data credit budget is used up",
    severity="medium", recoverable=False, human_review=False))


class QueryError(ValueError):
    """The request cannot be turned into a search. Raised before a workflow exists, so nothing is spent."""


def affordable_companies() -> int:
    """How many companies one call can enrich without passing the per-call ceiling (two searches in the worst case)."""
    searches = 2 * 15 * leads.SEARCH_CREDITS
    each = leads.ENRICH_CREDITS + 5 * leads.SEARCH_CREDITS  # enrichment plus the founder lookup fallback
    return max(1, min(25, int((settings.crustdata_max_credits_per_call - searches) // each)))


def parse_query(text: str) -> dict:
    low = " ".join((text or "").lower().split())
    city = next((v for name, v in CITIES.items() if re.search(rf"\b{name}\b", low)), None)
    if city is None:
        names = ", ".join(dict.fromkeys(v[0] for v in CITIES.values()))
        raise QueryError(f"Name one of these cities in the request: {names}.")
    found = ROUNDS.search(low)
    round_type = re.sub(r"[- ]", "_", found.group(1)) if found else "series_a"
    months = 12
    if m := re.search(r"\b(?:last|past)\s+(\d{1,2})\s+months?\b", low):
        months = max(1, min(int(m.group(1)), 36))
    elif re.search(r"\b(?:last|past)\s+(?:2|two)\s+years\b", low):
        months = 24
    limit = affordable_companies()
    asked = re.search(r"\b(?:find|top|list|show)\s+(?:me\s+)?(\d{1,2})\b", low)
    want = max(1, min(int(asked.group(1)), limit)) if asked else limit
    industry = next((label for word, label in INDUSTRIES.items() if word in low), None)
    return {"city": city[0], "state_abbr": city[1], "country": city[2], "round_type": round_type, "months": months,
            "want": want, "industry": industry or "AI"}


def round_label(round_type: str) -> str:
    return round_type.replace("_", " ").title()


def _understand(sctx: StepContext) -> StepResult:
    query = parse_query(sctx.ctx["input"]["text"])
    shown = {"industry": query["industry"], "city": query["city"], "round": round_label(query["round_type"]),
             "months": query["months"], "companies": query["want"]}
    return StepResult(output=query, decision=f"{query['industry']} companies in {query['city']}",
                      reason=f"{round_label(query['round_type'])} in the last {query['months']} months, "
                             f"up to {query['want']} companies", ctx_patch={"query": query, "fields": shown})


def _find_companies(sctx: StepContext) -> StepResult:
    q = sctx.ctx["query"]
    args = {k: q[k] for k in ("city", "state_abbr", "country", "round_type", "months", "want")}
    if q["industry"] != "AI":  # the tool searches the AI categories unless told otherwise
        args["category_queries"] = [q["industry"]]
    out = sctx.tool(TOOL, **args)
    live = out["delivery"] == "crustdata"
    return StepResult(
        output=out, decision=f"{out['count']} companies found" if live else "No data fetched",
        reason=f"{out['credits_used']:g} Crustdata credits used" if live else out["notes"],
        ctx_patch={"sourcing": {"delivery": out["delivery"], "count": out["count"], "credits_used": out["credits_used"]}})


def _criteria(db, wf) -> list[str]:
    result = (wf.context or {}).get("sourcing")
    if result is None:
        return ["the company search did not run"]
    if result["delivery"] != "crustdata":
        wf.outcome = "Crustdata is not configured, so no companies were fetched"
    else:
        wf.outcome = f"{result['count']} companies shortlisted ({result['credits_used']:g} Crustdata credits)"
    return []


DEFINITION = registry.register(WorkflowDefinition(
    key=DEFINITION_KEY, function_key=FUNCTION_KEY, name="Company Sourcing", agent_scopes=AGENT_SCOPES,
    completion_criteria=_criteria,
    steps=[
        StepDef("understand", "Understand the request", _understand, action="Turn the request into search filters"),
        StepDef("find_companies", "Find companies", _find_companies, action="Search Crustdata and look up founders",
                allowed_tools=(TOOL,)),
    ]))


def start(db, user, text: str):
    """Validate first, then create the workflow. The caller submits it to the runner."""
    q = parse_query(text)
    title = f"{q['industry']} companies in {q['city']}, {round_label(q['round_type'])}"
    return wf_engine.create_workflow(
        db, DEFINITION, org_id=user.org_id, title=title, created_by=user.id,
        context={"input": {"text": text.strip()}, "overrides": {}, "faults": [], "faults_consumed": []})
