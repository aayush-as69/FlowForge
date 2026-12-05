import assert from "node:assert/strict";
import { test } from "node:test";
import { csvOf, dayChange } from "./format.js";

const series = (...counts) => counts.map((completed, i) => ({ date: `2026-12-0${i + 1}`, completed }));

test("dayChange compares the last day with the one before it", () => {
  assert.equal(dayChange(series(1, 6, 9)), 50);
  assert.equal(dayChange(series(10, 5)), -50);
  assert.equal(dayChange(series(4, 4)), 0);
});

test("dayChange returns null instead of inventing a number", () => {
  assert.equal(dayChange(series(0, 5)), null); // nothing to compare against
  assert.equal(dayChange(series(5)), null);
  assert.equal(dayChange([]), null);
  assert.equal(dayChange(undefined), null);
});

test("csvOf quotes cells and defuses spreadsheet formulas", () => {
  const out = csvOf([["a", 'say "hi"'], ["=SUM(A1)", null]]);
  assert.equal(out, '"a","say ""hi"""\r\n"'=SUM(A1)",""');
});
