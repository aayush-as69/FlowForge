// Period comparison helpers for the dashboard and analytics pages.
// The API only reports "the last N days". The previous equal period is therefore derived from two calls:
// the last N days and the last 2N days, previous = (last 2N) - (last N). Counts are exact; rates are rebuilt from
// counts that were themselves rounded to 0.1%, so they can be off by a fraction of a point.

/** Longest window we can compare: the API accepts at most 365 days and we need twice the window. */
export const MAX_COMPARE_DAYS = 182;
export const MAX_DAYS = 365;

/** Parse a user-typed day count into an integer within 1..MAX_DAYS, or null when it is not usable. */
export function parseDays(text) {
  const s = String(text ?? "").trim();
  if (!/^\d+$/.test(s)) return null;
  const n = Number(s);
  return n >= 1 && n <= MAX_DAYS ? n : null;
}

/** Percentage change from prev to cur. null when undefined (no previous value, or nothing before to compare). */
export function pctChange(cur, prev) {
  if (cur === null || cur === undefined || prev === null || prev === undefined) return null;
  if (prev === 0) return cur === 0 ? 0 : null;
  return ((cur - prev) / Math.abs(prev)) * 100;
}

const pct = (part, whole) => (whole > 0 ? Math.round((part / whole) * 1000) / 10 : 0);
const nonNeg = (n) => Math.max(0, n);

/** Summarise one overview response into plain numbers used for comparison. */
export function summarize(o) {
  const v = o.volume, r = o.rates;
  return {
    started: v.started, completed: v.completed, failed: v.failed,
    success_pct: r.success_pct, automation_pct: r.automation_pct, human_pct: r.human_intervention_pct, exception_pct: r.exception_pct,
    avg_hours: o.approval_latency?.avg_hours ?? null, decided: o.approval_latency?.decided ?? 0,
    savings: o.roi?.savings ?? 0, hours_saved: o.roi?.hours_saved ?? 0,
  };
}

/** The window before `cur` (last N days), derived from `dbl` (last 2N days). null when either is missing or mismatched. */
export function previousPeriod(cur, dbl) {
  if (!cur || !dbl || dbl.window_days !== cur.window_days * 2) return null;
  const c = summarize(cur), d = summarize(dbl);
  const started = nonNeg(d.started - c.started), completed = nonNeg(d.completed - c.completed), failed = nonNeg(d.failed - c.failed);
  const auto = (x) => Math.round((x.automation_pct * x.completed) / 100);
  const withExc = (x) => Math.round((x.exception_pct * x.started) / 100);
  const automated = nonNeg(auto(d) - auto(c));
  const decided = nonNeg(d.decided - c.decided);
  let avgHours = null;
  if (decided > 0 && d.avg_hours !== null) {
    avgHours = c.avg_hours !== null && c.decided > 0 ? (d.avg_hours * d.decided - c.avg_hours * c.decided) / decided : d.avg_hours;
  }
  return {
    started, completed, failed, decided,
    success_pct: pct(completed, completed + failed),
    automation_pct: pct(automated, completed),
    human_pct: completed > 0 ? Math.round((100 - pct(automated, completed)) * 10) / 10 : 0,
    exception_pct: pct(nonNeg(withExc(d) - withExc(c)), started),
    avg_hours: avgHours === null ? null : Math.max(0, Math.round(avgHours * 100) / 100),
    savings: d.savings - c.savings, hours_saved: Math.round((d.hours_saved - c.hours_saved) * 10) / 10,
  };
}

/**
 * Per-day completions for the current and previous windows, aligned by position. Only available when the
 * 2N-day response still has a day-by-day series for every day (the API caps `daily` at 30 days, so N <= 15).
 */
export function comparableDaily(cur, dbl) {
  if (!cur?.daily || !dbl?.daily) return null;
  const n = cur.daily.length;
  if (n === 0 || cur.window_days !== n || dbl.daily.length !== n * 2) return null;
  return { current: cur.daily, previous: dbl.daily.slice(0, n) };
}

/** Label for how a window compares: "vs previous 7 days". */
export const compareLabel = (days) => `vs previous ${days} day${days === 1 ? "" : "s"}`;

/** "2026-11-12" to "12 Nov" for chart axes. */
export function shortDate(iso) {
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}
