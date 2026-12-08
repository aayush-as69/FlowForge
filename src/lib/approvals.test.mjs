import assert from "node:assert/strict";
import { test } from "node:test";
import { amountOf, approvalTimeline, budgetOf, filterApprovals, needsNote, waitingHours } from "./approvals.js";

const A = { id: 1, kind: "approval", level: 3, status: "pending", assigned_role: "admin", escalated: false, title: "Switches", requester: "Sneha", workflow_ref: "WF-1", created_at: "2026-12-05T10:00:00Z", supporting_data: { selected: { total: 360400 } } };

test("amountOf prefers the selected offer, then the top ranked one", () => {
  assert.equal(amountOf(A), 360400);
  assert.equal(amountOf({ supporting_data: { offers: [{ rank: 2, total: 1 }, { rank: 1, total: 9 }] } }), 9);
  assert.equal(amountOf({ supporting_data: {} }), null);
  assert.equal(amountOf({}), null);
});

test("timeline for a pending approval ends at the awaiting decision step", () => {
  const t = approvalTimeline(A);
  assert.deepEqual(t.map((s) => s.key), ["requested", "routed", "decision", "resume"]);
  assert.equal(t[2].state, "current");
  assert.equal(t[3].state, "pending");
});

test("timeline for escalated and decided approvals", () => {
  assert.ok(approvalTimeline({ ...A, escalated: true }).some((s) => s.key === "escalated"));
  const rej = approvalTimeline({ ...A, status: "rejected", decided_by: "Aarav", decided_by_role: "admin", decided_at: "2026-12-05T11:00:00Z", decision_note: "too high" });
  const d = rej.find((s) => s.key === "decision");
  assert.equal(d.label, "Rejected");
  assert.equal(d.tone, "red");
  assert.equal(d.detail, "too high");
  assert.equal(rej[rej.length - 1].label, "Workflow cancelled");
});

test("waitingHours measures pending time to now and decided time to the decision", () => {
  assert.equal(Math.round(waitingHours(A, Date.parse("2026-12-05T13:00:00Z"))), 3);
  assert.equal(Math.round(waitingHours({ ...A, status: "approved", decided_at: "2026-12-05T11:00:00Z" }, Date.parse("2027-01-01T00:00:00Z"))), 1);
});

test("filterApprovals by text, level, risk and kind", () => {
  const rows = [A, { ...A, id: 2, level: 2, risk_level: "low", title: "Monitors", requester: "Ananya", kind: "exception_review" }];
  assert.deepEqual(filterApprovals(rows, { q: "ananya" }).map((a) => a.id), [2]);
  assert.deepEqual(filterApprovals(rows, { level: "3" }).map((a) => a.id), [1]);
  assert.deepEqual(filterApprovals(rows, { risk: "low" }).map((a) => a.id), [2]);
  assert.deepEqual(filterApprovals(rows, { kind: "exception_review" }).map((a) => a.id), [2]);
});

test("needsNote only for level 3 approve/reject/modify", () => {
  assert.equal(needsNote(A, "approve"), true);
  assert.equal(needsNote(A, "escalate"), false);
  assert.equal(needsNote({ ...A, level: 2 }, "reject"), false);
});

test("builder approvals show the amount and budget from their extracted fields", () => {
  const a = { supporting_data: { fields: { amount: 48000, budget: 50000 }, flags: [] } };
  assert.equal(amountOf(a), 48000);
  assert.equal(budgetOf(a), 50000);
  assert.equal(budgetOf({ supporting_data: { fields: { amount: 48000 } } }), null);
});
