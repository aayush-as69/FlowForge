import test from "node:test";
import assert from "node:assert/strict";
import { filterCommands, moveActive, scoreCommand, workflowRef } from "./commands.js";

const items = [
  { id: "a", label: "Dashboard", group: "Go to" },
  { id: "b", label: "Approval Center", group: "Go to", keywords: ["Review"] },
  { id: "c", label: "Audit Trail", group: "Go to", keywords: ["Insights"] },
  { id: "d", label: "Theme: Dark", group: "Actions", keywords: ["appearance", "dark mode"] },
];

test("an empty query keeps every command in its original order", () => {
  assert.deepEqual(filterCommands(items, "  ").map((i) => i.id), ["a", "b", "c", "d"]);
});

test("label prefix beats word prefix beats keyword match", () => {
  assert.deepEqual(filterCommands(items, "a").map((i) => i.id), ["b", "c", "a", "d"]);
  assert.equal(scoreCommand(items[1], "center") > scoreCommand(items[1], "review"), true);
  assert.deepEqual(filterCommands(items, "dark mode").map((i) => i.id), ["d"]);
  assert.deepEqual(filterCommands(items, "insights").map((i) => i.id), ["c"]);
  assert.deepEqual(filterCommands(items, "zzz"), []);
});

test("workflow references are normalised for the API", () => {
  assert.equal(workflowRef("wf-1029"), "WF-1029");
  assert.equal(workflowRef(" WF 7 "), "WF-7");
  assert.equal(workflowRef("laptop"), null);
});

test("arrow movement wraps and handles empty lists", () => {
  assert.equal(moveActive(0, 1, 3), 1);
  assert.equal(moveActive(2, 1, 3), 0);
  assert.equal(moveActive(0, -1, 3), 2);
  assert.equal(moveActive(-1, 1, 3), 0);
  assert.equal(moveActive(0, 1, 0), -1);
});
