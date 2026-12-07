import assert from "node:assert/strict";
import { test } from "node:test";
import { GAP, NODE_H, NODE_W, TRIGGER_H, curve, dropIndexFor, insertIndexAt, insertSlotY, layoutFlow, slotY } from "./layout.js";

const steps = [{ id: "a", type: "extract" }, { id: "b", type: "rule", on_fail: "block" }, { id: "c", type: "notify" }];

test("layout stacks trigger, steps and outcome with one edge between neighbours", () => {
  const l = layoutFlow(steps);
  assert.deepEqual(l.nodes.map((n) => n.id), ["__trigger", "a", "b", "c", "__outcome"]);
  assert.equal(l.nodes[1].y, TRIGGER_H + GAP);
  assert.equal(l.nodes[2].y, TRIGGER_H + GAP + NODE_H + GAP);
  assert.equal(l.edges.length, 4);
  assert.deepEqual(l.edges.map((e) => e.insertIndex), [0, 1, 2, 3]);
  assert.equal(l.nodes[1].x, -NODE_W / 2);
});

test("only policy checks get a failure branch, coloured by on_fail", () => {
  const l = layoutFlow(steps);
  assert.equal(l.branches.length, 1);
  assert.equal(l.branches[0].tone, "red");
  assert.equal(layoutFlow([{ id: "r", type: "rule", on_fail: "approval" }]).branches[0].tone, "amber");
  assert.ok(l.bounds.maxX > l.nodes[1].x + NODE_W, "bounds include the branch pill");
  assert.ok(l.bounds.maxY > l.nodes[3].y + NODE_H);
});

test("curves leave and enter vertically or horizontally", () => {
  assert.match(curve(0, 0, 0, 100), /^M0,0 C0,50 0,50 0,100$/);
  assert.match(curve(0, 0, 100, 20, "h"), /^M0,0 C50,0 50,20 100,20$/);
});

test("insert and drop indexes follow node centres", () => {
  const l = layoutFlow(steps);
  const mid = (i) => l.nodes[i + 1].y + NODE_H / 2;
  assert.equal(insertIndexAt(l, 0), 0);
  assert.equal(insertIndexAt(l, mid(0) + 1), 1);
  assert.equal(insertIndexAt(l, 9999), 3);
  assert.equal(dropIndexFor(l, 2, mid(0) - 5), 0);
  assert.equal(dropIndexFor(l, 2, mid(0) - 5, 1), 1, "min keeps the pinned first step first");
  assert.equal(dropIndexFor(l, 0, 9999), 2);
});

test("slot markers sit in the gaps", () => {
  const l = layoutFlow(steps);
  assert.equal(slotY(l, 2, 0), l.nodes[1].y - GAP / 2);
  assert.equal(slotY(l, 0, 2), l.nodes[3].y + NODE_H + GAP / 2);
  assert.equal(insertSlotY(l, 3), l.nodes[4].y - GAP / 2);
  assert.equal(insertSlotY(l, 1), l.nodes[2].y - GAP / 2);
});
