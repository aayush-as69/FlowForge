import assert from "node:assert/strict";
import { test } from "node:test";
import { canRedo, canUndo, createHistory, push, redo, undo } from "./history.js";

test("push, undo and redo walk the stack and a new edit clears redo", () => {
  let h = createHistory("a");
  h = push(h, "b", { now: 0 });
  h = push(h, "c", { now: 5000 });
  assert.equal(h.present, "c");
  h = undo(h);
  assert.equal(h.present, "b");
  assert.ok(canRedo(h));
  h = redo(h);
  assert.equal(h.present, "c");
  h = undo(undo(h));
  assert.equal(h.present, "a");
  assert.equal(canUndo(h), false);
  assert.equal(undo(h), h);
  h = push(h, "z", { now: 9000 });
  assert.equal(canRedo(h), false);
});

test("typing in the same field coalesces into a single undo step", () => {
  let h = createHistory("");
  h = push(h, "a", { key: "name", now: 0 });
  h = push(h, "ab", { key: "name", now: 100 });
  h = push(h, "abc", { key: "name", now: 200 });
  assert.equal(h.past.length, 1);
  assert.equal(undo(h).present, "");
  h = push(h, "abcd", { key: "name", now: 5000 }); // pause: new step
  assert.equal(h.past.length, 2);
  h = push(h, "abcd!", { key: "other", now: 5100 });
  assert.equal(h.past.length, 3);
  assert.equal(push(h, h.present), h);
});

test("history is capped", () => {
  let h = createHistory(0);
  for (let i = 1; i <= 150; i++) h = push(h, i, { now: i * 10000 });
  assert.equal(h.past.length, 100);
});
