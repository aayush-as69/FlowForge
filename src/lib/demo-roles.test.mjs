import assert from "node:assert/strict";
import { test } from "node:test";
import { availableDemoRoles, roleCanAccessPath } from "./demo-roles.mjs";

test("demo role options come only from an enabled runtime response", () => {
  assert.deepEqual(availableDemoRoles({ enabled: false, roles: ["admin"] }), []);
  assert.deepEqual(availableDemoRoles({ enabled: true, roles: ["admin", "requester", "unknown"] }), [
    { role: "admin", label: "admin" }, { role: "requester", label: "requester" },
  ]);
});

test("role switching preserves a route only when the new role can read it", () => {
  assert.equal(roleCanAccessPath("/approvals/12", ["approvals:read"]), true);
  assert.equal(roleCanAccessPath("/approvals", []), false);
  assert.equal(roleCanAccessPath("/analytics", []), false);
  assert.equal(roleCanAccessPath("/dashboard", []), true);
});
