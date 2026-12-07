// Pure helpers for the visual canvas editor: structural edits, live validation and dry-run states.
import { uniqueId } from "./builder.js";

export const MAX_STEPS = 20;
const ID_RE = /^[a-z][a-z0-9_]*$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** Insert `step` at `index` (clamped). Never mutates. */
export function insertStep(steps, index, step) {
  const at = Math.max(0, Math.min(steps.length, index));
  return [...steps.slice(0, at), step, ...steps.slice(at)];
}

/** Move the step at `from` so that it ends up at index `to` (final position). */
export function reorderSteps(steps, from, to) {
  if (from < 0 || from >= steps.length) return steps;
  const target = Math.max(0, Math.min(steps.length - 1, to));
  if (target === from) return steps;
  const next = steps.slice();
  const [item] = next.splice(from, 1);
  next.splice(target, 0, item);
  return next;
}

/** The "understand" step must stay first, so nothing may be placed (or moved) above it. */
export const minIndex = (steps) => (steps[0]?.type === "extract" ? 1 : 0);

/** Copy of the step at `index` placed right after it, with a fresh id. Unchanged (id null) for the extract step. */
export function duplicateStep(steps, index) {
  const s = steps[index];
  if (!s || s.type === "extract") return { steps, id: null };
  const id = uniqueId(steps, s.type);
  const copy = { ...JSON.parse(JSON.stringify(s)), id, name: `${s.name} (copy)`.slice(0, 100) };
  return { steps: insertStep(steps, index + 1, copy), id };
}

const isNum = (v) => typeof v === "number" && !Number.isNaN(v);

/**
 * Mirror of the server's checks, computed live so the canvas can flag problems as people type.
 * Returns { global: string[], byStep: { [stepId]: string[] } }. The server stays the authority on publish.
 */
export function validateSteps(steps) {
  const byStep = {};
  const global = [];
  const add = (id, msg) => { (byStep[id] ||= []).push(msg); };
  if (!steps.length) return { global: ["Add at least one step."], byStep };
  if (steps.length > MAX_STEPS) global.push(`A workflow can have at most ${MAX_STEPS} steps.`);
  const seen = new Set();
  let flaggedBefore = false;
  steps.forEach((s) => {
    const id = s.id;
    if (!ID_RE.test(id || "")) add(id, "Id must be lowercase letters, digits or _.");
    else if (seen.has(id)) add(id, `Duplicate id “${id}”.`);
    seen.add(id);
    if (!s.name || !String(s.name).trim()) add(id, "Give this step a name.");
    else if (s.name.length > 100) add(id, "Name is longer than 100 characters.");
    if (s.type === "rule") {
      const conds = s.conditions || [];
      if (!conds.length) add(id, "Add at least one condition.");
      if (conds.length > 10) add(id, "At most 10 conditions.");
      conds.forEach((c, i) => {
        if (c.op === "exists") return;
        const v = c.value;
        const empty = v === undefined || v === "" || (Array.isArray(v) && !v.length);
        if (empty) add(id, `Condition ${i + 1}: enter a value.`);
        else if (["<", "<=", ">", ">="].includes(c.op) && !isNum(v)) add(id, `Condition ${i + 1}: “${c.op}” needs a number.`);
      });
      if (s.on_fail === "approval") flaggedBefore = true;
      if ((s.message || "").length > 300) add(id, "Message is longer than 300 characters.");
    } else if (s.type === "approval") {
      if (s.when === "flagged" && !flaggedBefore) add(id, "“Only if flagged” needs an earlier policy check that flags for approval.");
    } else if (s.type === "notify") {
      if (!s.message || !String(s.message).trim()) add(id, "Write the message to send.");
      if (s.channel === "email" && s.to && s.to !== "requester" && !EMAIL_RE.test(s.to)) add(id, "“To” must be “requester” or an email address.");
    }
  });
  const extracts = steps.filter((s) => s.type === "extract").length;
  if (!extracts) global.push("Add an “Understand request” step so rules have fields to check.");
  else if (steps[0].type !== "extract") global.push("“Understand request” must be the first step.");
  else if (extracts > 1) global.push("Only one “Understand request” step is allowed.");
  return { global, byStep };
}

export const countProblems = (v) => v.global.length + Object.values(v.byStep).reduce((n, l) => n + l.length, 0);

// Visual state of a step after a dry run, derived from the server's trace row.
const RUN_STATE = { ok: "passed", passed: "passed", notified: "passed", flagged: "flagged", approval: "waiting", blocked: "blocked", skipped: "skipped" };
export function runStates(steps, trace) {
  const rows = Object.fromEntries((trace || []).map((t) => [t.id, t]));
  return Object.fromEntries(steps.map((s) => {
    const row = rows[s.id];
    return [s.id, row ? { state: RUN_STATE[row.result] || "passed", detail: row.detail, result: row.result } : { state: "unreached" }];
  }));
}
