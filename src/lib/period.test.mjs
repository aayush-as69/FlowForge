import assert from "node:assert/strict";
import { test } from "node:test";
import { comparableDaily, compareLabel, parseDays, pctChange, previousPeriod } from "./period.js";

const ov = (days, over = {}) => ({
  window_days: days, volume: { started: 10, completed: 8, failed: 2 }, rates: { success_pct: 80, automation_pct: 50, human_intervention_pct: 50, exception_pct: 20 },
  approval_latency: { avg_hours: 4, decided: 4 }, roi: { savings: 1000, hours_saved: 10 }, daily: [], ...over,
});

test("pctChange handles zero and missing baselines", () => {
  assert.equal(pctChange(110, 100), 10);
  assert.equal(pctChange(50, 100), -50);
  assert.equal(pctChange(0, 0), 0);
  assert.equal(pctChange(5, 0), null);
  assert.equal(pctChange(null, 5), null);
});

test("parseDays accepts whole days 1..365 only", () => {
  assert.equal(parseDays("14"), 14);
  assert.equal(parseDays(" 365 "), 365);
  for (const bad of ["", "0", "366", "1.5", "-3", "abc", null]) assert.equal(parseDays(bad), null);
});

test("previousPeriod subtracts the last N days from the last 2N days", () => {
  const cur = ov(7);
  const dbl = ov(14, { volume: { started: 30, completed: 20, failed: 4 }, rates: { success_pct: 83.3, automation_pct: 60, human_intervention_pct: 40, exception_pct: 10 },
    approval_latency: { avg_hours: 6, decided: 12 }, roi: { savings: 4000, hours_saved: 25 } });
  const p = previousPeriod(cur, dbl);
  assert.equal(p.started, 20);
  assert.equal(p.completed, 12);
  assert.equal(p.failed, 2);
  assert.equal(p.success_pct, 85.7);
  assert.equal(p.automation_pct, 66.7); // (12 - 4) / 12
  assert.equal(p.exception_pct, 5); // (3 - 2) / 20
  assert.equal(p.avg_hours, 7); // (72 - 16) / 8
  assert.equal(p.savings, 3000);
  assert.equal(p.hours_saved, 15);
});

test("previousPeriod refuses mismatched windows and never goes negative", () => {
  assert.equal(previousPeriod(ov(7), ov(30)), null);
  assert.equal(previousPeriod(null, ov(14)), null);
  const p = previousPeriod(ov(7), ov(14, { volume: { started: 5, completed: 5, failed: 0 } }));
  assert.equal(p.started, 0);
  assert.equal(p.success_pct, 0);
});

test("comparableDaily needs a full per-day series for both windows", () => {
  const day = (i) => ({ date: `2026-11-${String(i + 1).padStart(2, "0")}`, completed: i });
  const cur = ov(3, { daily: [3, 4, 5].map(day) });
  const dbl = ov(6, { daily: [0, 1, 2, 3, 4, 5].map(day) });
  const c = comparableDaily(cur, dbl);
  assert.deepEqual(c.previous.map((d) => d.completed), [0, 1, 2]);
  const big = new Array(30).fill(day(0));
  assert.equal(comparableDaily(ov(30, { daily: big }), ov(60, { daily: big })), null);
});

test("compareLabel pluralises", () => {
  assert.equal(compareLabel(1), "vs previous 1 day");
  assert.equal(compareLabel(7), "vs previous 7 days");
});
