// Matching and ranking for the command palette. Pure functions, so they are unit-tested without a browser.

const norm = (s) => String(s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").trim();

/** 0 = no match; higher is better. Whole-label prefix beats word prefix beats substring beats keyword. */
export function scoreCommand(item, query) {
  const q = norm(query);
  if (!q) return 1;
  const label = norm(item.label);
  if (label === q) return 100;
  if (label.startsWith(q)) return 80;
  if (label.split(/[\s/&·-]+/).some((w) => w.startsWith(q))) return 60;
  if (label.includes(q)) return 40;
  const words = q.split(/\s+/);
  const hay = `${label} ${norm(item.group)} ${(item.keywords || []).map(norm).join(" ")}`;
  if (words.every((w) => hay.includes(w))) return 20;
  return 0;
}

/** Keeps the caller's order for an empty query; otherwise best matches first, ties in original order. */
export function filterCommands(items, query) {
  return items
    .map((item, i) => ({ item, i, s: scoreCommand(item, query) }))
    .filter((r) => r.s > 0)
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .map((r) => r.item);
}

/** A workflow reference such as "wf-1029" or "WF 1029" in the canonical form the API accepts ("WF-1029"), else null. */
export function workflowRef(query) {
  const m = /^\s*wf[\s-]?(\d{1,7})\s*$/i.exec(query || "");
  return m ? `WF-${m[1]}` : null;
}

/** Index to move to from `i` by `delta` within `n` items, wrapping around; -1 when the list is empty. */
export function moveActive(i, delta, n) {
  if (!n) return -1;
  return ((i < 0 ? (delta > 0 ? -1 : 0) : i) + delta + n) % n;
}

export const isMac = () => typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
