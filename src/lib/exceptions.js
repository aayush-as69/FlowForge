/** Pure helpers for the exceptions view. Derived only from fields GET /exceptions returns. */

export const SEVERITY_ORDER = ["low", "medium", "high", "critical"];
const RESOLVED = ["auto_resolved", "resolved_by_human", "rejected"];

export const isResolved = (e) => RESOLVED.includes(e.status);
export const needsPerson = (e) => ["awaiting_review", "escalated", "failed"].includes(e.status);

/**
 * Severity mapping (documented, tested):
 *  1. Start from the severity the exception engine assigned (low | medium | high); unknown values count as medium.
 *  2. Raise it one level (capped at "critical") when the exception is still unresolved AND either
 *       - it is not recoverable by the engine, or
 *       - it has already failed or been escalated (automation could not contain it).
 *  3. Resolved exceptions keep their original severity; they are history, not a live risk.
 * So: a failed, non-recoverable high-severity exception is "critical"; a retrying low one stays "low".
 */
export function severityOf(e) {
  const base = SEVERITY_ORDER.includes(e.severity) ? e.severity : "medium";
  if (isResolved(e)) return base;
  const raise = e.recoverable === false || ["failed", "escalated"].includes(e.status);
  if (!raise) return base;
  return SEVERITY_ORDER[Math.min(SEVERITY_ORDER.indexOf(base) + 1, SEVERITY_ORDER.length - 1)];
}

/**
 * Lifecycle: detected -> retry -> outcome. Each stage is { key, label, state } with state one of
 * done | current | skipped | pending | failed. `outcome.label` names the third stage ("Resolved", "Escalated", ...).
 * Progress is a 0-100 figure for a progress bar: 25 detected, 50 retrying, 75 waiting on a person, 100 finished.
 */
export function lifecycle(e) {
  const tried = (e.attempts || 0) > 0 || (e.resolution_trace || []).length > 0;
  const status = e.status;
  const detected = { key: "detected", label: "Detected", state: "done" };
  let retry;
  if (["retrying", "resolving"].includes(status)) retry = { key: "retry", label: "Retrying", state: "current" };
  else if (tried) retry = { key: "retry", label: "Retry", state: "done" };
  else retry = { key: "retry", label: "Retry", state: status === "failed" || e.recoverable === false ? "skipped" : "pending" };

  let outcome;
  let percent;
  if (["auto_resolved", "resolved_by_human"].includes(status)) { outcome = { key: "outcome", label: status === "auto_resolved" ? "Resolved automatically" : "Resolved by a person", state: "done" }; percent = 100; }
  else if (status === "rejected") { outcome = { key: "outcome", label: "Rejected", state: "done" }; percent = 100; }
  else if (status === "failed") { outcome = { key: "outcome", label: "Failed", state: "failed" }; percent = 100; }
  else if (status === "escalated") { outcome = { key: "outcome", label: "Escalated", state: "current" }; percent = 75; }
  else if (status === "awaiting_review") { outcome = { key: "outcome", label: "Awaiting review", state: "current" }; percent = 75; }
  else { outcome = { key: "outcome", label: "Resolved", state: "pending" }; percent = ["retrying", "resolving"].includes(status) ? 50 : 25; }
  return { stages: [detected, retry, outcome], percent, outcome };
}

export function progressTone(e) {
  if (e.status === "failed") return "red";
  if (isResolved(e)) return "green";
  return needsPerson(e) ? "amber" : "blue";
}

export function filterExceptions(items, { q = "", severity = "", category = "" } = {}) {
  const needle = q.trim().toLowerCase();
  return items.filter((e) => {
    if (severity && severityOf(e) !== severity) return false;
    if (category && e.category !== category) return false;
    if (!needle) return true;
    return [e.code, e.category, e.message, e.workflow_ref, e.workflow_title, e.resolution, e.resolved_by, e.status]
      .some((v) => typeof v === "string" && v.toLowerCase().includes(needle));
  });
}
