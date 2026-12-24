/** Pure helpers for the audit trail: categorisation, client-side filters, grouping and CSV/JSON export. */

/** Category per action prefix (the part before the first "."). Unknown prefixes fall into "other". */
export const CATEGORIES = [
  { key: "auth", label: "Authentication", prefixes: ["auth"] },
  { key: "policy", label: "Policy", prefixes: ["policy", "policies"] },
  { key: "market", label: "Market intelligence", prefixes: ["market"] },
  { key: "workflow", label: "Workflow", prefixes: ["workflow", "step", "decision", "vendors", "plan"] },
  { key: "fulfilment", label: "Vendor & delivery", prefixes: ["order", "goods", "invoice"] },
  { key: "tool", label: "Tool call", prefixes: ["tool"] },
  { key: "approval", label: "Approval", prefixes: ["approval"] },
  { key: "exception", label: "Exception", prefixes: ["exception"] },
  { key: "request", label: "Request", prefixes: ["request"] },
  { key: "config", label: "Configuration", prefixes: ["vendor", "integration", "builder", "definition"] },
  { key: "other", label: "Other", prefixes: [] },
];

export function categoryOf(action) {
  const prefix = String(action || "").split(".")[0].toLowerCase();
  return (CATEGORIES.find((c) => c.prefixes.includes(prefix)) || CATEGORIES[CATEGORIES.length - 1]).key;
}

export const categoryLabel = (key) => (CATEGORIES.find((c) => c.key === key) || CATEGORIES[CATEGORIES.length - 1]).label;

const parse = (v) => {
  if (!v) return null;
  const s = typeof v === "string" && /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(v) ? `${v.replace(" ", "T")}Z` : v;
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
};

/** Local calendar day key (YYYY-MM-DD) for grouping and for the date-range filter. */
export function dayKey(ts) {
  const d = parse(ts);
  if (!d) return "";
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** True when any filter the API cannot do is set (category, status, date range). */
export const hasClientFilters = (f) => Boolean(f.category || f.status || f.from || f.to);

/** Filters: actor (actor_type), category, status, from/to (inclusive YYYY-MM-DD, local days) and text. */
export function filterEvents(events, { actor = "", category = "", status = "", from = "", to = "", q = "" } = {}) {
  const needle = q.trim().toLowerCase();
  return events.filter((e) => {
    if (actor && e.actor_type !== actor) return false;
    if (category && categoryOf(e.action) !== category) return false;
    if (status && (e.status || "") !== status) return false;
    if (from || to) {
      const day = dayKey(e.ts);
      if (!day || (from && day < from) || (to && day > to)) return false;
    }
    if (!needle) return true;
    return [e.action, e.actor, e.reason, e.workflow_ref, e.result, e.status]
      .some((v) => typeof v === "string" && v.toLowerCase().includes(needle));
  });
}

/** Groups events (already newest first) into [{ day, events }] preserving order. */
export function groupByDay(events) {
  const groups = [];
  for (const e of events) {
    const day = dayKey(e.ts) || "unknown";
    const last = groups[groups.length - 1];
    if (last && last.day === day) last.events.push(e);
    else groups.push({ day, events: [e] });
  }
  return groups;
}

/**
 * Spreadsheet formula-injection guard: a text cell starting with = + - @ (or a tab / carriage return, which Excel also
 * treats as a formula lead-in) is prefixed with an apostrophe so it is read as text.
 */
export function sanitizeCell(value) {
  if (value === null || value === undefined) return "";
  const s = typeof value === "string" ? value : typeof value === "object" ? JSON.stringify(value) : String(value);
  return /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
}

const quote = (s) => `"${s.replace(/"/g, '""')}"`;

export const CSV_COLUMNS = [
  ["id", (e) => e.id], ["timestamp", (e) => e.ts], ["workflow", (e) => e.workflow_ref], ["actor_type", (e) => e.actor_type],
  ["actor", (e) => e.actor], ["category", (e) => categoryOf(e.action)], ["action", (e) => e.action], ["result", (e) => e.result],
  ["status", (e) => e.status], ["reason", (e) => e.reason], ["duration_ms", (e) => e.duration_ms], ["input", (e) => e.input], ["output", (e) => e.output],
];

export function toCsv(events) {
  const lines = [CSV_COLUMNS.map(([h]) => h).join(",")];
  for (const e of events) lines.push(CSV_COLUMNS.map(([, get]) => quote(sanitizeCell(get(e)))).join(","));
  return `${lines.join("\r\n")}\r\n`;
}

export const toJson = (events) => JSON.stringify(events, null, 2);

/** Triggers a browser download of text content (client-side Blob). Returns false where no DOM is available. */
export function downloadText(filename, text, mime) {
  if (typeof document === "undefined" || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return false;
  const url = URL.createObjectURL(new Blob([text], { type: `${mime};charset=utf-8` }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return true;
}
