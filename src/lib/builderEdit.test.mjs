import assert from "node:assert/strict";
import { test } from "node:test";
import { newStep } from "./builder.js";
import { countProblems, duplicateStep, insertStep, minIndex, reorderSteps, runStates, validateSteps } from "./builderEdit.js";

test("insert and reorder give the final position without mutating", () => {
  const s = [{ id: "a" }, { id: "b" }, { id: "c" }];
  assert.deepEqual(insertStep(s, 1, { id: "x" }).map((x) => x.id), ["a", "x", "b", "c"]);
  assert.deepEqual(insertStep(s, 99, { id: "x" }).map((x) => x.id), ["a", "b", "c", "x"]);
  assert.deepEqual(reorderSteps(s, 0, 2).map((x) => x.id), ["b", "c", "a"]);
  assert.deepEqual(reorderSteps(s, 2, 0).map((x) => x.id), ["c", "a", "b"]);
  assert.equal(reorderSteps(s, 1, 1), s);
  assert.deepEqual(s.map((x) => x.id), ["a", "b", "c"]);
});

test("the extract step is pinned first and cannot be duplicated", () => {
  assert.equal(minIndex([{ type: "extract" }, { type: "rule" }]), 1);
  assert.equal(minIndex([{ type: "rule" }]), 0);
  const ex = newStep("extract", []);
  const steps = [ex, newStep("notify", [ex])];
  assert.equal(duplicateStep(steps, 0).id, null);
  const d = duplicateStep(steps, 1);
  assert.equal(d.steps.length, 3);
  assert.equal(d.steps[2].id, d.id);
  assert.notEqual(d.id, steps[1].id);
  assert.match(d.steps[2].name, /\(copy\)$/);
});

test("live validation mirrors the server rules", () => {
  const ok = [newStep("extract", [])];
  assert.equal(countProblems(validateSteps(ok)), 0);
  const rule = { ...newStep("rule", ok), on_fail: "block", conditions: [{ field: "amount", op: "<=", value: "" }] };
  const v = validateSteps([...ok, rule, { ...newStep("approval", []), when: "flagged", id: "ap" }, { ...newStep("notify", []), id: "n" }]);
  assert.match(v.byStep.rule[0], /enter a value/);
  assert.match(v.byStep.ap[0], /needs an earlier policy check/);
  assert.match(v.byStep.n[0], /Write the message/);
  assert.match(validateSteps([newStep("notify", [])]).global.join(" "), /Understand request/);
  assert.match(validateSteps([newStep("approval", []), newStep("extract", [])]).global.join(" "), /first step/);
  assert.deepEqual(validateSteps([]).global, ["Add at least one step."]);
});

test("run states come from the dry-run trace and unreached steps are marked", () => {
  const steps = [{ id: "u" }, { id: "r" }, { id: "a" }, { id: "n" }];
  const st = runStates(steps, [{ id: "u", result: "ok" }, { id: "r", result: "blocked", detail: "no" }]);
  assert.equal(st.u.state, "passed");
  assert.equal(st.r.state, "blocked");
  assert.equal(st.a.state, "unreached");
  assert.equal(runStates(steps, [{ id: "a", result: "skipped" }]).a.state, "skipped");
  assert.equal(runStates(steps, [{ id: "a", result: "approval" }]).a.state, "waiting");
});
