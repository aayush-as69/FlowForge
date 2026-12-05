import assert from "node:assert/strict";
import { test } from "node:test";
import { dropIndex, layoutNodes, outcomeOf } from "./FlowCanvas.jsx";

const steps = ["a", "b", "c"].map((id) => ({ id, type: "rule", name: id.toUpperCase(), conditions: [] }));

test("layoutNodes places start, every step in order, then end, left to right", () => {
  const { nodes, width } = layoutNodes(steps);
  assert.deepEqual(nodes.map((n) => n.id), ["__start", "a", "b", "c", "__end"]);
  const xs = nodes.map((n) => n.x);
  assert.deepEqual([...xs].sort((p, q) => p - q), xs);
  assert.ok(width > xs.at(-1));
  assert.deepEqual(nodes.filter((n) => n.kind === "step").map((n) => n.index), [0, 1, 2]);
});

test("dropIndex turns a drop position into the step's new place in the order", () => {
  const { nodes } = layoutNodes(steps);
  const centre = (id) => { const n = nodes.find((x) => x.id === id); return n.x + n.w / 2; };
  assert.equal(dropIndex(steps, 0, centre("a")), 0); // dropped where it started
  assert.equal(dropIndex(steps, 0, centre("c") + 10), 2); // past the last step
  assert.equal(dropIndex(steps, 2, centre("a") - 10), 0); // before the first step
  assert.equal(dropIndex(steps, 0, centre("b") + 5), 1); // between b and c
});

test("outcomeOf maps dry-run results to a colour", () => {
  assert.equal(outcomeOf("blocked"), "block");
  assert.equal(outcomeOf("flagged"), "flag");
  assert.equal(outcomeOf("Needs approval"), "flag");
  assert.equal(outcomeOf("passed"), "pass");
  assert.equal(outcomeOf(undefined), "pass");
});
