import assert from "node:assert/strict";
import { test } from "node:test";
import { filterExceptions, lifecycle, severityOf } from "./exceptions.js";

const ex = (o) => ({ severity: "medium", recoverable: true, status: "awaiting_review", attempts: 1, resolution_trace: [], ...o });

test("severityOf keeps the engine severity for contained exceptions", () => {
  assert.equal(severityOf(ex({ severity: "low", status: "retrying" })), "low");
  assert.equal(severityOf(ex({ severity: "medium" })), "medium");
  assert.equal(severityOf(ex({ severity: "weird" })), "medium");
});

test("severityOf raises one level for unresolved exceptions automation could not contain", () => {
  assert.equal(severityOf(ex({ severity: "high", status: "failed", recoverable: false })), "critical");
  assert.equal(severityOf(ex({ severity: "medium", status: "escalated" })), "high");
  assert.equal(severityOf(ex({ severity: "low", recoverable: false })), "medium");
  assert.equal(severityOf(ex({ severity: "high", status: "escalated" })), "critical");
});

test("severityOf leaves resolved exceptions at their original severity", () => {
  assert.equal(severityOf(ex({ severity: "high", status: "resolved_by_human", recoverable: false })), "high");
  assert.equal(severityOf(ex({ severity: "low", status: "auto_resolved" })), "low");
});

test("lifecycle walks detected -> retry -> outcome", () => {
  const retrying = lifecycle(ex({ status: "retrying" }));
  assert.deepEqual(retrying.stages.map((s) => s.state), ["done", "current", "pending"]);
  assert.equal(retrying.percent, 50);
  const auto = lifecycle(ex({ status: "auto_resolved" }));
  assert.deepEqual(auto.stages.map((s) => s.state), ["done", "done", "done"]);
  assert.equal(auto.outcome.label, "Resolved automatically");
  assert.equal(auto.percent, 100);
  const esc = lifecycle(ex({ status: "escalated" }));
  assert.equal(esc.outcome.label, "Escalated");
  assert.equal(esc.percent, 75);
  const failed = lifecycle(ex({ status: "failed", attempts: 0, recoverable: false }));
  assert.deepEqual(failed.stages.map((s) => s.state), ["done", "skipped", "failed"]);
});

test("filterExceptions by severity, category and text", () => {
  const rows = [ex({ id: 1, code: "PRICE_ANOMALY", category: "vendor", message: "Price high" }), ex({ id: 2, code: "TIMEOUT", category: "integration", severity: "low", status: "auto_resolved", message: "ERP" })];
  assert.deepEqual(filterExceptions(rows, { severity: "low" }).map((e) => e.id), [2]);
  assert.deepEqual(filterExceptions(rows, { category: "vendor" }).map((e) => e.id), [1]);
  assert.deepEqual(filterExceptions(rows, { q: "erp" }).map((e) => e.id), [2]);
  assert.equal(filterExceptions(rows, {}).length, 2);
});
