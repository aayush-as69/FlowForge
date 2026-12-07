export function ageLabel(hours) {
  if (hours < 1) return "under 1h";
  if (hours < 48) return `${Math.round(hours)}h`;
  return `${Math.round(hours / 24)}d`;
}

export function filterItems(items, tab) {
  if (tab === "mine") return items.filter((i) => i.mine);
  if (tab === "overdue") return items.filter((i) => i.overdue);
  if (tab === "all") return items;
  return items.filter((i) => ({ approvals: "approval", exceptions: "exception", failed: "failed_workflow" })[tab] === i.type);
}

/**
 * Priority of an action-center item, derived from fields the API returns:
 *  - urgent: overdue (waiting 24h+), an escalated approval, or a high-severity exception that failed/escalated
 *  - high:   Level 3 or high-risk approvals, high-severity exceptions, failed workflows
 *  - low:    low-severity exceptions
 *  - normal: everything else
 */
export function priorityOf(item) {
  if (item.overdue || item.escalated) return "urgent";
  if (item.type === "exception" && item.severity === "high" && ["failed", "escalated"].includes(item.status)) return "urgent";
  if (item.type === "failed_workflow") return "high";
  if (item.type === "approval" && (item.level === 3 || item.risk_level === "high")) return "high";
  if (item.type === "exception") return item.severity === "high" ? "high" : item.severity === "low" ? "low" : "normal";
  return "normal";
}

export const PRIORITY_RANK = { urgent: 0, high: 1, normal: 2, low: 3 };

/** Status filter values: "actionable" = you can act on it, "blocked" = visible but not yours to decide, "overdue" = waiting 24h+. */
export function matchesStatus(item, status) {
  if (!status) return true;
  if (status === "overdue") return Boolean(item.overdue);
  if (status === "actionable") return Boolean(item.mine);
  if (status === "blocked") return !item.mine;
  return true;
}

/** Free-text match over the fields shown on a task card. */
export function matchesText(item, q) {
  const needle = (q || "").trim().toLowerCase();
  if (!needle) return true;
  return [item.title, item.summary, item.workflow_ref, item.code, item.assigned_role, item.type, item.status]
    .some((v) => typeof v === "string" && v.toLowerCase().includes(needle));
}

/** Tab + search + type/priority/status filters, then sorted by priority (urgent first) and age (oldest first). */
export function applyFilters(items, { tab = "all", q = "", type = "", priority = "", status = "" } = {}) {
  return filterItems(items, tab)
    .filter((i) => (!type || i.type === type) && (!priority || priorityOf(i) === priority) && matchesStatus(i, status) && matchesText(i, q))
    .sort((a, b) => PRIORITY_RANK[priorityOf(a)] - PRIORITY_RANK[priorityOf(b)] || b.age_hours - a.age_hours);
}

/**
 * What a bulk action may touch. Approve/reject: approvals you can decide; Level 3 is excluded because it needs a
 * written justification per decision. Retry: failed workflows you may operate.
 */
export function bulkEligible(item, action) {
  if (!item.mine) return false;
  if (action === "approve" || action === "reject") {
    return item.type === "approval" && (item.options || []).includes(action) && item.level !== 3;
  }
  if (action === "retry") return item.type === "failed_workflow";
  return false;
}

export const itemKey = (i) => `${i.type}-${i.id}`;
