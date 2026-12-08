/** Pure helpers for the approvals view. Everything is derived from the fields GET /approvals returns. */

const TIME = (v) => {
  if (!v) return 0;
  const s = typeof v === "string" && /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(v) ? `${v.replace(" ", "T")}Z` : v;
  const t = new Date(s).getTime();
  return Number.isNaN(t) ? 0 : t;
};

/** The order value being approved: the recommended offer's total, else the top-ranked offer's, else a builder workflow's amount. */
export function amountOf(a) {
  const sd = a?.supporting_data || {};
  if (typeof sd.selected?.total === "number") return sd.selected.total;
  const top = (sd.offers || []).find((o) => o.rank === 1 && typeof o.total === "number");
  if (top) return top.total;
  return typeof sd.fields?.amount === "number" ? sd.fields.amount : null; // builder workflows carry extracted fields
}

export function budgetOf(a) {
  const sd = a?.supporting_data || {};
  if (typeof sd.budget === "number") return sd.budget;
  return typeof sd.fields?.budget === "number" ? sd.fields.budget : null;
}

/** Hours an approval has been waiting (pending) or took (decided). */
export function waitingHours(a, now = Date.now()) {
  const start = TIME(a.created_at);
  if (!start) return 0;
  const end = a.status === "pending" ? now : TIME(a.decided_at) || now;
  return Math.max(0, (end - start) / 3600000);
}

/** Free text + level + risk filters (client-side, over the page the API returned). */
export function filterApprovals(items, { q = "", level = "", risk = "", kind = "" } = {}) {
  const needle = q.trim().toLowerCase();
  return items.filter((a) => {
    if (level && String(a.level) !== String(level)) return false;
    if (risk && a.risk_level !== risk) return false;
    if (kind && a.kind !== kind) return false;
    if (!needle) return true;
    return [a.title, a.summary, a.workflow_ref, a.workflow_title, a.requester, a.assigned_role, a.decided_by, a.status]
      .some((v) => typeof v === "string" && v.toLowerCase().includes(needle));
  });
}

/**
 * Approval timeline built only from the approval record. Each entry: { key, label, at, actor, detail, tone, state }.
 * state is "done" | "current" | "pending". The API returns no per-step history for an approval, so nothing is invented:
 * escalation has no timestamp and is shown as such.
 */
export function approvalTimeline(a) {
  const out = [];
  out.push({ key: "requested", label: a.kind === "exception_review" ? "Exception raised for review" : "Approval requested", at: a.created_at,
    actor: a.requester || "FlowForge", detail: a.workflow_title || a.workflow_ref, tone: "blue", state: "done" });
  out.push({ key: "routed", label: `Routed to ${a.assigned_role}`, at: a.created_at, actor: "FlowForge",
    detail: a.level === 3 ? "Level 3: human decision with written justification" : "Level 2: review and confirm", tone: "slate", state: "done" });
  if (a.escalated) out.push({ key: "escalated", label: "Escalated to a higher role", at: null, actor: null, detail: `Now assigned to ${a.assigned_role}`, tone: "orange", state: "done" });
  if (a.status === "pending") {
    out.push({ key: "decision", label: "Awaiting decision", at: null, actor: a.assigned_role, detail: null, tone: "amber", state: "current" });
    out.push({ key: "resume", label: "Workflow resumes", at: null, actor: null, detail: null, tone: "slate", state: "pending" });
  } else {
    const tone = a.status === "rejected" ? "red" : "green";
    const verb = { approved: "Approved", rejected: "Rejected", modified: "Modified and approved" }[a.status] || a.status;
    out.push({ key: "decision", label: verb, at: a.decided_at, actor: a.decided_by ? `${a.decided_by}${a.decided_by_role ? ` (${a.decided_by_role})` : ""}` : null,
      detail: a.decision_note || null, tone, state: "done" });
    out.push({ key: "resume", label: a.status === "rejected" ? "Workflow cancelled" : "Workflow resumed", at: a.decided_at, actor: "FlowForge", detail: null, tone: "slate", state: "done" });
  }
  return out;
}

export const LEVEL_LABEL = { 2: "Level 2 · Review", 3: "Level 3 · Human decision" };

/** Level-3 decisions require a written justification (the API enforces it; the UI checks it first). */
export const needsNote = (a, action) => a.level === 3 && ["approve", "reject", "modify"].includes(action);
