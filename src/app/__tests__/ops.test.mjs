import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import AuthProvider from "../../components/AuthProvider.jsx";
import { ToastProvider } from "../../components/overlay.jsx";
import Vendors from "../(app)/vendors/page.jsx";
import Integrations from "../(app)/integrations/page.jsx";
import Policies from "../(app)/policies/page.jsx";
import Workflows from "../(app)/workflows/page.jsx";
import Functions from "../(app)/functions/page.jsx";
import { mockFetch } from "../../test/helpers.mjs";

afterEach(cleanup);

const user = (role) => ({ id: 1, name: "Test", email: `${role}@x.test`, role });
const app = (el) => h(AuthProvider, null, h(ToastProvider, null, el));
const admin = (perms) => ({ "GET /auth/me": { user: user("admin"), permissions: perms } });

const VENDORS = [
  { id: 1, name: "Apex Tech", approved: true, available: true, categories: ["laptop"], catalog: { laptop: 90000 }, historical_avg: { laptop: 80000 }, rating: 4.7, warranty_years: 3, delivery_days: 3, reliability_score: 94, compliance_score: 96, contact_email: "s@apex.test", notes: null },
  { id: 2, name: "Dealzone", approved: false, available: true, categories: ["monitor"], catalog: {}, historical_avg: {}, rating: 3.1, warranty_years: 1, delivery_days: 9, reliability_score: 60, compliance_score: 55, contact_email: null, notes: "Not onboarded" },
];

test("vendors: search and status filter narrow the table, a row opens the profile, and approval toggles via PATCH", async () => {
  const calls = mockFetch({ ...admin(["vendors:read", "vendors:write"]), "GET /vendors": VENDORS, "PATCH /vendors/2": { ...VENDORS[1], approved: true } });
  render(app(h(Vendors)));
  await waitFor(() => assert.ok(screen.getByText("Apex Tech")));
  fireEvent.change(screen.getByLabelText("Search vendors"), { target: { value: "monitor" } });
  assert.equal(screen.queryByText("Apex Tech"), null);
  fireEvent.change(screen.getByLabelText("Search vendors"), { target: { value: "" } });
  fireEvent.click(screen.getByText("Dealzone"));
  const dialog = await waitFor(() => screen.getByRole("dialog"));
  assert.ok(within(dialog).getByText("Not onboarded"));
  fireEvent.click(within(dialog).getByText("Approve vendor"));
  await waitFor(() => assert.deepEqual(calls.find((c) => c.key === "PATCH /vendors/2").body, { approved: true }));
});

test("vendors: read-only users get the profile but no approval buttons", async () => {
  mockFetch({ ...admin(["vendors:read"]), "GET /vendors": VENDORS });
  render(app(h(Vendors)));
  await waitFor(() => assert.ok(screen.getByText("Apex Tech")));
  fireEvent.click(screen.getByText("Apex Tech"));
  const dialog = await waitFor(() => screen.getByRole("dialog"));
  assert.ok(within(dialog).getByText("Catalog price vs history"));
  assert.equal(within(dialog).queryByText("Revoke approval"), null);
});

const INTEGRATIONS = [
  { id: 1, key: "email", name: "Email", description: "d", provider: "SMTP (mail.x)", mode: "live", status: "connected", latency_ms: 40, last_checked_at: null, capabilities: ["Send email"], calls_total: 10, failures_total: 1 },
  { id: 2, key: "erp", name: "ERP", description: "d", provider: "SAP (simulated)", mode: "mock", status: "disconnected", latency_ms: null, last_checked_at: null, capabilities: [], calls_total: 0, failures_total: 0 },
];

test("integrations: live vs simulated vs disconnected states, details list env vars, reconnect uses PATCH", async () => {
  const calls = mockFetch({ ...admin(["integrations:read", "integrations:manage"]), "GET /integrations": INTEGRATIONS, "PATCH /integrations/erp": { ...INTEGRATIONS[1], status: "connected" }, "POST /integrations/email/check": INTEGRATIONS[0] });
  render(app(h(Integrations)));
  await waitFor(() => assert.ok(screen.getByText("Connected · live")));
  assert.ok(screen.getAllByText("Disconnected").length >= 1);
  fireEvent.click(screen.getAllByText("Details")[0]);
  const dialog = await waitFor(() => screen.getByRole("dialog"));
  assert.ok(within(dialog).getByText("SMTP_HOST"));
  fireEvent.keyDown(document, { key: "Escape" });
  fireEvent.click(screen.getAllByText("Run health check")[0]);
  await waitFor(() => assert.ok(calls.some((c) => c.key === "POST /integrations/email/check")));
  fireEvent.click(screen.getByText("Reconnect"));
  await waitFor(() => assert.deepEqual(calls.find((c) => c.key === "PATCH /integrations/erp").body, { status: "connected" }));
});

test("integrations: viewers without manage rights see no action buttons", async () => {
  mockFetch({ ...admin(["integrations:read"]), "GET /integrations": INTEGRATIONS });
  render(app(h(Integrations)));
  await waitFor(() => assert.ok(screen.getByText("Connected · live")));
  assert.equal(screen.queryByText("Run health check"), null);
  assert.equal(screen.queryByText("Reconnect"), null);
});

const POLICIES = [
  { id: 1, key: "a", name: "Budget ceiling", category: "budget", params: { max_amount: 1000000 }, severity: "block", enabled: true, description: "d", version: 3, updated_by: null, updated_at: null },
  { id: 2, key: "b", name: "Docs", category: "documentation", params: { fields: ["purpose"] }, severity: "warn", enabled: false, description: "d2", version: 1, updated_by: null, updated_at: null },
];

test("policies: grouped by category with active/inactive state; edit opens a form and saves via PATCH", async () => {
  const calls = mockFetch({ ...admin(["policies:read", "policies:write"]), "GET /policies": POLICIES, "PATCH /policies/1": POLICIES[0] });
  render(app(h(Policies)));
  await waitFor(() => assert.ok(screen.getByText("Budget ceiling")));
  assert.ok(screen.getAllByText("Inactive").length >= 1);
  fireEvent.click(screen.getByLabelText("Edit Budget ceiling"));
  const dialog = await waitFor(() => screen.getByRole("dialog"));
  fireEvent.change(within(dialog).getByDisplayValue("1000000"), { target: { value: "500000" } });
  fireEvent.click(within(dialog).getByText("Save policy"));
  await waitFor(() => assert.deepEqual(calls.find((c) => c.key === "PATCH /policies/1").body, { params: { max_amount: 500000 }, severity: "block" }));
});

test("policies: read-only role cannot edit or toggle", async () => {
  mockFetch({ ...admin(["policies:read"]), "GET /policies": POLICIES });
  render(app(h(Policies)));
  await waitFor(() => assert.ok(screen.getByText("Budget ceiling")));
  assert.equal(screen.queryByLabelText("Edit Budget ceiling"), null);
  assert.ok(screen.getByText(/Read-only/));
});

test("workflows list: shows rows, status/function filters and an empty state with clear filters", async () => {
  const row = { id: 3, ref: "WF-1003", title: "Laptops", function_key: "procurement", status: "waiting_human", current_step: "approval", progress: { done: 6, total: 12 }, requester: "A", amount: 90000, is_demo: false, pending_approvals: 1, created_at: new Date().toISOString().slice(0, 19), started_at: null, completed_at: null };
  const calls = mockFetch({ ...admin(["workflows:read"]), "GET /functions": [{ key: "procurement", name: "Procurement", status: "active" }] });
  // route the list by query: failed returns nothing, everything else returns the row
  globalThis.fetch = ((orig) => async (url, init) => {
    if (String(url).startsWith("/api/workflows?")) return { ok: true, status: 200, json: async () => (String(url).includes("status=failed") ? { items: [], page: 1, pages: 1, total: 0 } : { items: [row], page: 1, pages: 1, total: 1 }) };
    return orig(url, init);
  })(globalThis.fetch);
  render(app(h(Workflows)));
  await waitFor(() => assert.ok(screen.getByText("Laptops")));
  assert.ok(screen.getByText("Waiting · 1 pending"));
  fireEvent.click(screen.getByText("Failed"));
  await waitFor(() => assert.ok(screen.getByText("No workflows match")));
  fireEvent.click(screen.getAllByText("Clear filters")[0]);
  await waitFor(() => assert.ok(screen.getByText("Laptops")));
  assert.ok(calls.length > 0);
});

test("functions: tiles link to active functions, planned ones are not links, search filters", async () => {
  mockFetch({ ...admin(["workflows:read"]), "GET /functions": [
    { key: "procurement", name: "Procurement", description: "buy", status: "active", outcome: "PO", stats: { total: 4, active: 1, completed: 3 } },
    { key: "hr", name: "HR Onboarding", description: "hire", status: "planned", outcome: "x", stats: null }] });
  render(app(h(Functions)));
  await waitFor(() => assert.ok(screen.getByText("HR Onboarding")));
  assert.equal(screen.getByText("Procurement").closest("a").getAttribute("href"), "/functions/procurement");
  assert.equal(screen.getByText("HR Onboarding").closest("a"), null);
  fireEvent.change(screen.getByLabelText("Search functions"), { target: { value: "hire" } });
  assert.equal(screen.queryByText("Procurement"), null);
});
