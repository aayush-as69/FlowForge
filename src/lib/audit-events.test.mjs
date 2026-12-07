import assert from "node:assert/strict";
import { test } from "node:test";
import { categoryOf, filterEvents, groupByDay, sanitizeCell, toCsv, toJson, hasClientFilters } from "./audit-events.js";

test("categoryOf derives the category from the action prefix", () => {
  assert.equal(categoryOf("auth.login"), "auth");
  assert.equal(categoryOf("auth.login_failed"), "auth");
  assert.equal(categoryOf("policy.updated"), "policy");
  assert.equal(categoryOf("market.benchmarked"), "market");
  assert.equal(categoryOf("market.research_price"), "market");
  assert.equal(categoryOf("workflow.completed"), "workflow");
  assert.equal(categoryOf("step.completed"), "workflow");
  assert.equal(categoryOf("approval.decided"), "approval");
  assert.equal(categoryOf("exception.retry"), "exception");
  assert.equal(categoryOf("request.submitted"), "request");
  assert.equal(categoryOf("vendor.updated"), "config");
  assert.equal(categoryOf("tool.crm_get_stakeholder"), "tool");
  assert.equal(categoryOf("decision.made"), "workflow");
  assert.equal(categoryOf("vendors.evaluated"), "workflow");
  assert.equal(categoryOf("hr.verify_new_hire"), "other");
  assert.equal(categoryOf(""), "other");
  assert.equal(categoryOf(null), "other");
});

const EVENTS = [
  { id: 3, ts: "2026-12-05T10:00:00Z", actor_type: "user", actor: "Aarav", action: "approval.decided", status: "approved", reason: "ok", workflow_ref: "WF-1" },
  { id: 2, ts: "2026-12-04T10:00:00Z", actor_type: "ai", actor: "Agent", action: "market.benchmarked", status: "recorded", reason: "above market" },
  { id: 1, ts: "2026-12-04T09:00:00Z", actor_type: "system", actor: "Engine", action: "auth.login", status: "ok", reason: null },
];

test("filterEvents combines actor, category, status, date range and text", () => {
  assert.equal(filterEvents(EVENTS, {}).length, 3);
  assert.deepEqual(filterEvents(EVENTS, { actor: "ai" }).map((e) => e.id), [2]);
  assert.deepEqual(filterEvents(EVENTS, { category: "auth" }).map((e) => e.id), [1]);
  assert.deepEqual(filterEvents(EVENTS, { status: "approved" }).map((e) => e.id), [3]);
  assert.deepEqual(filterEvents(EVENTS, { q: "ABOVE" }).map((e) => e.id), [2]);
  assert.deepEqual(filterEvents(EVENTS, { q: "wf-1" }).map((e) => e.id), [3]);
  assert.equal(filterEvents(EVENTS, { from: "0000-01-01", to: "9999-12-31" }).length, 3);
  assert.equal(filterEvents(EVENTS, { from: "9999-01-01" }).length, 0);
  assert.equal(filterEvents(EVENTS, { to: "0001-01-01" }).length, 0);
});

test("hasClientFilters is true only for filters the API cannot do", () => {
  assert.equal(hasClientFilters({ actor: "ai", q: "x" }), false);
  assert.equal(hasClientFilters({ category: "auth" }), true);
  assert.equal(hasClientFilters({ from: "2026-01-01" }), true);
});

test("groupByDay keeps order and groups consecutive days", () => {
  const g = groupByDay(EVENTS);
  assert.equal(g.length, 2);
  assert.deepEqual(g[1].events.map((e) => e.id), [2, 1]);
});

test("sanitizeCell neutralises spreadsheet formulas", () => {
  for (const bad of ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=x", "\r=x"]) assert.equal(sanitizeCell(bad), `'${bad}`);
  assert.equal(sanitizeCell("plain"), "plain");
  assert.equal(sanitizeCell(5), "5");
  assert.equal(sanitizeCell(null), "");
  assert.equal(sanitizeCell({ a: 1 }), '{"a":1}');
});

test("toCsv quotes cells, escapes quotes and sanitises formulas", () => {
  const csv = toCsv([{ id: 1, ts: "t", actor_type: "user", actor: '=HYPERLINK("x")', action: "auth.login", reason: 'said "hi", left', input: { a: 1 } }]);
  const [header, row] = csv.trim().split("\r\n");
  assert.ok(header.startsWith("id,timestamp,workflow,actor_type,actor,category,action"));
  assert.ok(row.includes('"\'=HYPERLINK(""x"")"'));
  assert.ok(row.includes('"said ""hi"", left"'));
  assert.ok(row.includes('"auth"'));
  assert.ok(row.includes('"{""a"":1}"'));
});

test("toJson round-trips the rows", () => {
  assert.deepEqual(JSON.parse(toJson(EVENTS)), EVENTS);
});
