import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import AuthProvider from "../../components/AuthProvider.jsx";
import BuilderHome from "../(app)/builder/page.jsx";
import BuilderEditor from "../(app)/builder/[id]/page.jsx";
import { mockFetch, status } from "../../test/helpers.mjs";
import { params } from "../../test/next-navigation-stub.mjs";

afterEach(cleanup);

const user = (role) => ({ id: 1, name: "Test", email: `${role}@x.test`, role });
const ADMIN = { "GET /auth/me": { user: user("admin"), permissions: ["policies:write", "workflows:operate"] } };
const SPEC = { steps: [
  { id: "understand", type: "extract", name: "Understand" },
  { id: "limit", type: "rule", name: "Limit", on_fail: "approval", message: "Over", conditions: [{ field: "amount", op: "<=", value: 5000 }] },
  { id: "notify", type: "notify", name: "Tell requester", message: "Done" },
] };
const DRAFT = { id: 9, key: "x", version: 1, name: "Draft flow", description: "", status: "draft", spec: SPEC, test_cases: [{ name: "small", fields: { amount: 10 }, expect: { outcome: "auto" } }], steps: 3, tests: 1, published_at: null };
const node = (name) => screen.getByRole("button", { name: new RegExp(`^Step \\d+: ${name}`) });
const steps = () => within(screen.getByRole("list", { name: "Workflow steps" })).getAllByRole("listitem").length;

async function open(def = DRAFT, extra = {}) {
  params.id = String(def.id);
  const calls = mockFetch({ ...ADMIN, [`GET /builder/definitions/${def.id}`]: def, ...extra });
  render(h(AuthProvider, null, h(BuilderEditor)));
  await waitFor(() => screen.getByLabelText("Workflow canvas"));
  return calls;
}

test("the canvas draws every step as a focusable node, with a text list of the same steps", async () => {
  await open();
  for (const n of ["Understand", "Limit", "Tell requester"]) assert.equal(node(n).getAttribute("tabindex") !== null, true);
  assert.equal(steps(), 3);
  assert.ok(screen.getByRole("group", { name: "Incoming request" }));
  assert.ok(screen.getByRole("group", { name: /^Outcome/ }));
  assert.ok(screen.getByText(/If it fails: Flag for approval/));
});

test("selecting a node opens its real fields, edits update the node and mark the draft unsaved", async () => {
  await open();
  assert.match(screen.getByRole("status").textContent, /No unsaved changes/);
  fireEvent.click(node("Limit"));
  assert.equal(node("Limit").getAttribute("aria-pressed"), "true");
  const value = screen.getByLabelText("Value of condition 1");
  assert.equal(value.value, "5000");
  fireEvent.change(value, { target: { value: "" } });
  await waitFor(() => assert.ok(screen.getAllByText(/Condition 1: enter a value/).length >= 1)); // live validation
  assert.match(node("Limit").getAttribute("aria-label"), /1 problem/);
  fireEvent.change(screen.getByLabelText("Step name"), { target: { value: "Spend cap" } });
  assert.ok(node("Spend cap"));
  assert.equal(screen.getByText("Save draft").disabled, false);
  assert.ok(screen.getByText("Unsaved changes"));
});

// The settings panel sits beside the canvas, far above the "Steps as a list" card. Picking a step from that list used to fill
// the panel out of sight, so Inspect looked dead: it must now bring the panel into view and move focus into it.
function watchScrolling() {
  const calls = [];
  const proto = window.HTMLElement.prototype;
  const had = Object.getOwnPropertyDescriptor(proto, "scrollIntoView");
  proto.scrollIntoView = function scrollIntoView(opts) { calls.push({ el: this, opts }); };
  return { calls, restore: () => { if (had) Object.defineProperty(proto, "scrollIntoView", had); else delete proto.scrollIntoView; } };
}

test("Inspect on a published step reveals and focuses the settings panel", async () => {
  const scroll = watchScrolling();
  try {
    await open({ ...DRAFT, id: 5, status: "published", published_at: "2026-01-01T00:00:00Z" });
    const panel = screen.getByLabelText("Settings panel");
    fireEvent.click(screen.getByRole("button", { name: "Inspect step 2" }));
    // plain booleans: assert.equal on DOM nodes builds a huge circular diff and hangs when it fails
    assert.ok(document.activeElement === panel, "focus should move into the settings panel");
    assert.ok(scroll.calls.length === 1 && scroll.calls[0].el === panel, "the settings panel should be scrolled into view once");
    assert.equal(scroll.calls[0].opts.block, "nearest"); // no jump when it is already on screen
    assert.equal(screen.getByLabelText("Value of condition 1").disabled, true); // the step it shows is the one picked
    assert.match(within(panel).getByText(/Step 2 of 3/).textContent, /Step 2 of 3/);
  } finally { scroll.restore(); }
});

test("Configure from the list reveals the panel for a draft too, while the canvas does not steal focus", async () => {
  const scroll = watchScrolling();
  try {
    await open();
    const panel = screen.getByLabelText("Settings panel");
    fireEvent.click(node("Limit")); // the canvas sits next to the panel already
    assert.equal(node("Limit").getAttribute("aria-pressed"), "true");
    assert.ok(document.activeElement !== panel, "a canvas click must not move focus into the panel");
    assert.equal(scroll.calls.length, 0);
    fireEvent.click(screen.getByRole("button", { name: "Configure step 3" }));
    assert.ok(document.activeElement === panel, "focus should move into the settings panel");
    assert.equal(scroll.calls.length, 1);
    assert.equal(node("Tell requester").getAttribute("aria-pressed"), "true");
    assert.ok(within(panel).getByText(/Step 3 of 3/));
  } finally { scroll.restore(); }
});

test("keyboard: arrows move between nodes, Delete removes, undo restores, Escape deselects", async () => {
  await open();
  const limit = node("Limit");
  fireEvent.click(limit);
  fireEvent.keyDown(limit, { key: "ArrowDown" });
  assert.equal(node("Tell requester").getAttribute("aria-pressed"), "true");
  fireEvent.keyDown(node("Tell requester"), { key: "Delete" });
  assert.equal(steps(), 2);
  assert.equal(screen.queryByRole("button", { name: /^Step \d+: Tell requester/ }), null);
  assert.equal(screen.getByLabelText("Undo (Ctrl+Z)").disabled, false);
  fireEvent.click(screen.getByLabelText("Undo (Ctrl+Z)"));
  assert.equal(steps(), 3);
  fireEvent.click(screen.getByLabelText("Redo (Ctrl+Shift+Z)"));
  assert.equal(steps(), 2);
  fireEvent.keyDown(node("Limit"), { key: "Enter" });
  assert.equal(node("Limit").getAttribute("aria-pressed"), "true");
  fireEvent.keyDown(node("Limit"), { key: "Escape" });
  assert.equal(node("Limit").getAttribute("aria-pressed"), "false");
});

test("Alt+Arrow reorders a node, never above the pinned first step, and the data order follows", async () => {
  const calls = await open(DRAFT, { "PUT /builder/definitions/9": DRAFT });
  fireEvent.keyDown(node("Tell requester"), { key: "ArrowUp", altKey: true });
  fireEvent.keyDown(node("Understand"), { key: "ArrowUp", altKey: true }); // pinned: nothing happens
  fireEvent.keyDown(node("Understand"), { key: "ArrowDown", altKey: true });
  fireEvent.click(screen.getByText("Save draft"));
  await waitFor(() => assert.ok(calls.some((c) => c.key === "PUT /builder/definitions/9")));
  assert.deepEqual(calls.find((c) => c.key === "PUT /builder/definitions/9").body.spec.steps.map((s) => s.id), ["understand", "notify", "limit"]);
});

test("palette, duplicate and node actions edit the step array", async () => {
  await open();
  fireEvent.click(screen.getByLabelText("Add Human approval step"));
  assert.equal(steps(), 4);
  assert.ok(screen.getByLabelText("Who must approve"));
  fireEvent.click(screen.getByLabelText("Duplicate Limit"));
  assert.equal(steps(), 5);
  assert.ok(screen.getByRole("button", { name: /^Step 3: Limit \(copy\)/ }));
  fireEvent.click(screen.getByLabelText("Delete Limit (copy)"));
  assert.equal(steps(), 4);
  assert.equal(screen.queryByLabelText("Duplicate Understand"), null, "the extract step cannot be duplicated");
});

test("beforeunload warns only while there are unsaved changes", async () => {
  await open();
  const ev = () => { const e = new window.Event("beforeunload", { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; };
  assert.equal(ev(), false);
  fireEvent.click(screen.getByLabelText("Add Notify step"));
  assert.equal(ev(), true);
});

test("publishing asks for confirmation first", async () => {
  const calls = await open(DRAFT, { "POST /builder/definitions/9/publish": DRAFT });
  fireEvent.click(screen.getByText("Publish"));
  assert.ok(screen.getByText("Publish this version?"));
  assert.equal(calls.some((c) => c.key.endsWith("/publish")), false);
  fireEvent.click(screen.getByText("Publish version"));
  await waitFor(() => assert.ok(calls.some((c) => c.key === "POST /builder/definitions/9/publish")));
});

test("a dry run paints each node by its result and stops showing them once the steps change", async () => {
  const trace = [{ id: "understand", name: "Understand", type: "extract", result: "ok", detail: "1 field" },
    { id: "limit", name: "Limit", type: "rule", result: "flagged", detail: "Over" }, { id: "notify", name: "Tell requester", type: "notify", result: "notified", detail: "Done" }];
  await open(DRAFT, { "POST /builder/test": { outcome: "approval", role: "manager", fields: {}, trace } });
  fireEvent.click(screen.getByRole("button", { name: "Test" }));
  await waitFor(() => assert.match(node("Limit").getAttribute("aria-label"), /test result flagged/));
  assert.match(node("Understand").getAttribute("aria-label"), /passed/);
  assert.ok(screen.getByRole("group", { name: "Outcome: Needs approval" }));
  fireEvent.click(screen.getByLabelText("Add Notify step"));
  assert.doesNotMatch(node("Limit").getAttribute("aria-label"), /test result/);
  assert.ok(screen.getByText(/Steps changed since this run/));
});

test("a published version is read-only on the canvas too", async () => {
  await open({ ...DRAFT, id: 5, status: "published", published_at: "2026-01-01T00:00:00Z" });
  assert.equal(screen.queryByLabelText("Add Notify step"), null);
  assert.equal(screen.queryByLabelText("Duplicate Limit"), null);
  fireEvent.click(node("Limit"));
  assert.equal(screen.getByLabelText("Value of condition 1").disabled, true);
  assert.ok(screen.getByText("Create new version"));
});

const ROWS = [
  { id: 1, key: "expense", version: 2, name: "Expense approval", description: "Spend rules", status: "published", steps: 4, tests: 3, runnable: true, versions: [{ id: 1, version: 2, status: "published" }] },
  { id: 2, key: "travel", version: 1, name: "Travel request", description: "", status: "draft", steps: 2, tests: 0, runnable: false, versions: [{ id: 2, version: 1, status: "draft" }] },
];

test("the list filters by search and status and offers a way back from an empty result", async () => {
  mockFetch({ ...ADMIN, "GET /builder/definitions": { items: ROWS }, "GET /builder/templates": [] });
  render(h(AuthProvider, null, h(BuilderHome)));
  await waitFor(() => screen.getByText("Travel request"));
  fireEvent.click(screen.getByRole("button", { name: /Draft/ }));
  assert.equal(screen.queryByText("Expense approval"), null);
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  fireEvent.change(screen.getByLabelText("Search workflows"), { target: { value: "spend" } });
  assert.ok(screen.getByText("Expense approval"));
  assert.equal(screen.queryByText("Travel request"), null);
  fireEvent.change(screen.getByLabelText("Search workflows"), { target: { value: "zzz" } });
  fireEvent.click(screen.getByText("Clear filters"));
  assert.ok(screen.getByText("Travel request"));
});

test("an empty list invites an admin to create the first workflow", async () => {
  mockFetch({ ...ADMIN, "GET /builder/definitions": { items: [] }, "GET /builder/templates": [] });
  render(h(AuthProvider, null, h(BuilderHome)));
  await waitFor(() => screen.getByText("No workflows yet"));
  assert.equal(screen.getAllByText("New workflow").length, 2);
});

test("using a template opens the dialog with it preselected", async () => {
  mockFetch({ ...ADMIN, "GET /builder/definitions": { items: ROWS }, "GET /builder/templates": [{ key: "t1", name: "Leave request", description: "d", steps: 3, tests: 2 }], "POST /builder/definitions": status(500, { detail: "boom" }) });
  render(h(AuthProvider, null, h(BuilderHome)));
  await waitFor(() => screen.getByText("Use template"));
  fireEvent.click(screen.getByText("Use template"));
  assert.equal(screen.getByDisplayValue("Leave request").value, "t1");
});
