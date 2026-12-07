import assert from "node:assert/strict";
import { test } from "node:test";
import { ageLabel, applyFilters, bulkEligible, filterItems, matchesStatus, priorityOf } from "./action-center.js";

const base = { age_hours: 2, overdue: false, mine: true };

test("priorityOf derives urgent / high / normal / low", () => {
  assert.equal(priorityOf({ ...base, type: "approval", overdue: true }), "urgent");
  assert.equal(priorityOf({ ...base, type: "approval", escalated: true }), "urgent");
  assert.equal(priorityOf({ ...base, type: "exception", severity: "high", status: "failed" }), "urgent");
  assert.equal(priorityOf({ ...base, type: "approval", level: 3 }), "high");
  assert.equal(priorityOf({ ...base, type: "approval", level: 2, risk_level: "high" }), "high");
  assert.equal(priorityOf({ ...base, type: "failed_workflow" }), "high");
  assert.equal(priorityOf({ ...base, type: "approval", level: 2, risk_level: "low" }), "normal");
  assert.equal(priorityOf({ ...base, type: "exception", severity: "medium", status: "awaiting_review" }), "normal");
  assert.equal(priorityOf({ ...base, type: "exception", severity: "low", status: "awaiting_review" }), "low");
});

test("applyFilters narrows by text, type, priority and status and sorts urgent first", () => {
  const rows = [
    { ...base, type: "approval", id: 1, title: "Laptop", level: 2, risk_level: "low", age_hours: 3 },
    { ...base, type: "approval", id: 2, title: "Switches", level: 3, age_hours: 5, mine: false },
    { ...base, type: "exception", id: 3, title: "Monitors", summary: "Vendor timeout", severity: "low", status: "awaiting_review", age_hours: 1 },
    { ...base, type: "failed_workflow", id: 4, title: "Chairs", overdue: true, age_hours: 30 },
  ];
  assert.deepEqual(applyFilters(rows, {}).map((i) => i.id), [4, 2, 1, 3]);
  assert.deepEqual(applyFilters(rows, { q: "timeout" }).map((i) => i.id), [3]);
  assert.deepEqual(applyFilters(rows, { type: "approval" }).map((i) => i.id), [2, 1]);
  assert.deepEqual(applyFilters(rows, { priority: "high" }).map((i) => i.id), [2]);
  assert.deepEqual(applyFilters(rows, { status: "blocked" }).map((i) => i.id), [2]);
  assert.deepEqual(applyFilters(rows, { status: "overdue" }).map((i) => i.id), [4]);
  assert.deepEqual(applyFilters(rows, { tab: "mine" }).map((i) => i.id), [4, 1, 3]);
  assert.equal(matchesStatus(rows[0], ""), true);
});

test("bulkEligible respects permissions, level and kind", () => {
  const ap = { type: "approval", mine: true, level: 2, options: ["approve", "reject"] };
  assert.equal(bulkEligible(ap, "approve"), true);
  assert.equal(bulkEligible({ ...ap, level: 3 }, "approve"), false);
  assert.equal(bulkEligible({ ...ap, mine: false }, "approve"), false);
  assert.equal(bulkEligible({ ...ap, options: ["escalate"] }, "reject"), false);
  assert.equal(bulkEligible({ type: "failed_workflow", mine: true }, "retry"), true);
  assert.equal(bulkEligible(ap, "retry"), false);
});

const items = [
  { type: "approval", mine: true, overdue: true }, { type: "approval", mine: false, overdue: false },
  { type: "exception", mine: true, overdue: false }, { type: "failed_workflow", mine: false, overdue: true },
];

test("ageLabel is compact and switches to days after two days", () => {
  assert.equal(ageLabel(0.3), "under 1h");
  assert.equal(ageLabel(5.4), "5h");
  assert.equal(ageLabel(47), "47h");
  assert.equal(ageLabel(72), "3d");
});

test("filterItems narrows by tab", () => {
  assert.equal(filterItems(items, "all").length, 4);
  assert.equal(filterItems(items, "mine").length, 2);
  assert.equal(filterItems(items, "overdue").length, 2);
  assert.equal(filterItems(items, "approvals").length, 2);
  assert.equal(filterItems(items, "exceptions").length, 1);
  assert.equal(filterItems(items, "failed").length, 1);
});
