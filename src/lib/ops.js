/** Pure helpers for the operations pages: workflows, vendors, policies, integrations, procurement. */

const DAY = 86400000;
const NO_ZONE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;
const ts = (v) => (v ? new Date(typeof v === "string" && NO_ZONE.test(v) ? `${v.replace(" ", "T")}Z` : v).getTime() : NaN);

export const DATE_RANGES = [
  { value: "", label: "Any time", ms: 0 },
  { value: "1d", label: "Last 24 hours", ms: DAY },
  { value: "7d", label: "Last 7 days", ms: 7 * DAY },
  { value: "30d", label: "Last 30 days", ms: 30 * DAY },
];

/** True when `value` falls inside the named range ("" means no limit). */
export function inDateRange(value, range, now = Date.now()) {
  const r = DATE_RANGES.find((x) => x.value === range);
  if (!r || !r.ms) return true;
  const t = ts(value);
  return !Number.isNaN(t) && now - t <= r.ms;
}

/** Wall-clock time between two timestamps, as a short phrase ("2m 5s"); "—" if unknown. */
export function elapsed(start, end) {
  const a = ts(start), b = end ? ts(end) : Date.now();
  if (Number.isNaN(a) || Number.isNaN(b)) return "—";
  const s = Math.max(0, Math.round((b - a) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d`;
}

export const progressPct = (p) => (p && p.total ? Math.round((p.done / p.total) * 100) : 0);

// ---- vendors
export const vendorDelta = (v, cat = "laptop") => {
  const q = v.catalog?.[cat], h = v.historical_avg?.[cat];
  return q && h ? Math.round(((q - h) / h) * 1000) / 10 : null;
};

/** Reliability/compliance bar tone. */
export const scoreTone = (n) => (n >= 90 ? "green" : n >= 75 ? "amber" : "red");

export function filterVendors(vendors, { q = "", status = "all" } = {}) {
  const needle = q.trim().toLowerCase();
  return vendors.filter((v) => {
    if (status === "approved" && !v.approved) return false;
    if (status === "unapproved" && v.approved) return false;
    if (status === "unavailable" && v.available) return false;
    if (!needle) return true;
    return [v.name, v.contact_email, ...(v.categories || [])].some((x) => String(x || "").toLowerCase().includes(needle));
  });
}

// ---- policies
export const POLICY_ORDER = ["budget", "category", "approval", "documentation", "organization", "vendor", "decision", "exception"];
export const POLICY_TITLES = {
  budget: "Budget", category: "Categories", approval: "Approval thresholds", documentation: "Documentation", organization: "Organization",
  vendor: "Vendor rules", decision: "Decision engine (autonomy levels)", exception: "Exception engine",
};
export const policyCategoryTitle = (c) => POLICY_TITLES[c] || (c ? c.charAt(0).toUpperCase() + c.slice(1) : "Other");

/** Groups policies by category in display order; unknown categories go last. */
export function groupPolicies(list, { q = "", state = "all" } = {}) {
  const needle = q.trim().toLowerCase();
  const keep = list.filter((p) => (state === "active" ? p.enabled : state === "inactive" ? !p.enabled : true)
    && (!needle || `${p.name} ${p.description} ${p.category}`.toLowerCase().includes(needle)));
  const cats = [...POLICY_ORDER, ...new Set(keep.map((p) => p.category).filter((c) => !POLICY_ORDER.includes(c)))];
  return cats.map((c) => ({ category: c, title: policyCategoryTitle(c), items: keep.filter((p) => p.category === c) })).filter((g) => g.items.length);
}

// ---- integrations
export const ENV_HELP = {
  email: { vars: [
    ["RESEND_API_KEY", "Resend API key. Sends over HTTPS, which works on hosts that block SMTP ports (such as Render's free tier). Used instead of SMTP when set.", true],
    ["RESEND_FROM", "Sender on a domain verified in Resend, for example FlowForge <noreply@yourdomain.com>.", false],
    ["SMTP_HOST", "SMTP server host name. Setting it switches the email adapter to live delivery over SMTP.", true],
    ["SMTP_PORT", "Server port (default 587).", false], ["SMTP_USER", "Login user.", false], ["SMTP_PASSWORD", "Login password.", false],
    ["SMTP_FROM", "From address (defaults to SMTP_USER).", false], ["SMTP_STARTTLS", "1 to upgrade with STARTTLS (default 1).", false],
    ["SMTP_REDIRECT_TO", "Sandbox: deliver every message to this one inbox.", false]] },
  market_intel: { vars: [
    ["OLOSTEP_API_KEY", "Olostep API key. Setting it switches Market Check to live web research.", true],
    ["OLOSTEP_BASE_URL", "API base URL (default https://api.olostep.com).", false], ["OLOSTEP_TIMEOUT", "Seconds before a research call gives up (default 45).", false],
    ["MARKET_TOLERANCE_PCT", "How far above or below market a quote may be before it is flagged (default 25).", false]] },
  people_data: { vars: [
    ["CRUSTDATA_API_KEY", "Crustdata API key. Empty keeps the tools simulated; they return an empty, labelled result and spend nothing.", true],
    ["CRUSTDATA_BASE_URL", "API endpoint (default https://api.crustdata.com).", false], ["CRUSTDATA_TIMEOUT", "Per-request timeout in seconds (default 60).", false],
    ["CRUSTDATA_MAX_CREDITS_PER_CALL", "Ceiling for one tool call (default 10).", false],
    ["CRUSTDATA_DAILY_CREDITS", "The organisation's rolling 24-hour credit budget (default 100).", false]] },
};
export const envHelpFor = (key) => ENV_HELP[key] || null;
/** A FlowForge-native system of record: live because its data is real, with nothing to configure. */
export const isNative = (i) => i.mode === "live" && /system of record/i.test(i.provider || "");

/** One display state per integration: live / simulated / degraded / disconnected. */
export function integrationState(i) {
  if (i.status === "disconnected") return { key: "disconnected", label: "Disconnected", tone: "red" };
  if (i.status === "degraded") return { key: "degraded", label: "Degraded", tone: "amber" };
  return { key: i.mode === "live" ? "live" : "simulated", label: i.mode === "live" ? "Connected · live" : "Connected · simulated", tone: "green" };
}

export const failureRate = (i) => (i.calls_total ? Math.round((i.failures_total / i.calls_total) * 1000) / 10 : 0);

export function filterIntegrations(list, { q = "", state = "all" } = {}) {
  const needle = q.trim().toLowerCase();
  return list.filter((i) => (state === "all" || integrationState(i).key === state)
    && (!needle || `${i.name} ${i.provider} ${i.description}`.toLowerCase().includes(needle)));
}

export const monogram = (name) => (name || "?").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

// ---- procurement form validation: returns { field: message }
export function validateProcurementForm(f) {
  const e = {};
  if (!String(f.item || "").trim()) e.item = "Say what you need.";
  const q = Number(f.quantity);
  if (f.quantity === "" || !Number.isInteger(q) || q < 1) e.quantity = "Whole number, at least 1.";
  else if (q > 1000) e.quantity = "At most 1,000 per request.";
  if (f.budget === "" || Number.isNaN(Number(f.budget)) || Number(f.budget) < 0) e.budget = "Enter a budget of 0 or more.";
  return e;
}
