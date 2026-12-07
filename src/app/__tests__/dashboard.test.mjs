import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import AuthProvider from "../../components/AuthProvider.jsx";
import Dashboard from "../(app)/dashboard/page.jsx";
import Analytics from "../(app)/analytics/page.jsx";
import { mockFetch, status } from "../../test/helpers.mjs";

afterEach(cleanup);

const ALL = ["dashboard:read", "approvals:read", "exceptions:read", "audit:read", "requests:create", "workflows:read"];
const me = (role, permissions) => ({ "GET /auth/me": { user: { id: 1, name: "T", email: "t@x.test", role }, permissions } });
const day = (d, n) => ({ date: `2026-12-${String(d).padStart(2, "0")}`, completed: n });

const SUMMARY = {
  metrics: { active_workflows: 3, completed_today: 4, pending_review: 2, open_exceptions: 1, automation_rate: 60, human_intervention: 40, completed_total: 20, avg_duration_s: 5 },
  throughput: [day(1, 1), day(2, 1), day(3, 2), day(4, 2), day(5, 3), day(6, 2), day(7, 4)],
  active: [{ id: 5, title: "Laptop for Ana", status: "running", current_step: "vendor_evaluation", created_at: "2026-12-07T10:00:00Z" }],
  recent_activity: [{ id: 1, ts: "2026-12-07T10:00:00Z", actor: "FlowForge", actor_type: "ai", action: "approval.requested", reason: "Over limit", result: "ok", workflow_id: 5, workflow: "Laptop for Ana" }],
  exception_counts: {}, integrations: [{ key: "erp", name: "ERP", status: "connected" }],
};
const OBS = { workflow_execution: { completed: 20, failed: 1, avg_duration_s: 5, p95_duration_s: 9 }, agent_actions: { ai: 3 }, tool_calls: { error: 0 }, exceptions: { total: 1, retries: 0 }, human_interventions: 2, api: { requests: 10, p50_ms: 5, p95_ms: 9, errors_4xx: 0, errors_5xx: 0 } };
const APPROVALS = { items: [{ id: 1, level: 2, assigned_role: "manager", created_at: "2026-12-07T09:00:00Z", title: "Approve 4 monitors" }], total: 2, page: 1, pages: 1 };

const ov = (days, over = {}) => ({
  window_days: days, function: null, volume: { started: 10, completed: 8, failed: 2, cancelled: 0, in_progress: 0 },
  rates: { success_pct: 80, automation_pct: 50, human_intervention_pct: 50, exception_pct: 20 }, avg_duration_s: 3,
  approval_latency: { decided: 4, avg_hours: 4, median_hours: 3, slowest_role: { role: "manager", count: 4, avg_hours: 4 }, by_role: [{ role: "manager", count: 4, avg_hours: 4 }] },
  failure_reasons: [{ code: "ERP_TIMEOUT", count: 2, recovered: 1 }], daily: [day(1, 1), day(2, 2)],
  roi: { currency: "INR", manual_cost: 100, ai_cost: 0, api_cost: 0, human_cost: 0, total_cost: 0, savings: 1000, hours_saved: 10, assumptions: { manual_minutes_per_request: 45, hourly_cost: 600, human_review_minutes: 8, llm_call_cost: 1.5, tool_call_cost: 0.2 } },
  ...over,
});

test("dashboard shows KPIs with week-over-week deltas, pending approvals and working quick actions", async () => {
  const calls = mockFetch({
    ...me("admin", ALL), "GET /dashboard/summary": SUMMARY, "GET /dashboard/observability": OBS, "GET /approvals?*": APPROVALS,
    "GET /analytics/overview?days=7": ov(7, { daily: SUMMARY.throughput.map((t) => t) }),
    "GET /analytics/overview?days=14": ov(14, { volume: { started: 30, completed: 20, failed: 4, cancelled: 0, in_progress: 0 }, daily: new Array(14).fill(day(1, 1)) }),
  });
  render(h(AuthProvider, null, h(Dashboard)));
  await waitFor(() => assert.ok(screen.getByText("Completed today")));
  assert.ok(screen.getByText("2 approvals waiting on a human"));
  for (const a of screen.getAllByRole("link", { name: /Review approvals/ })) assert.equal(a.getAttribute("href"), "/approvals");
  for (const a of screen.getAllByRole("link", { name: /Start procurement/ })) assert.equal(a.getAttribute("href"), "/functions/procurement");
  for (const a of screen.getAllByRole("link", { name: /Open builder/ })) assert.equal(a.getAttribute("href"), "/builder");
  await waitFor(() => assert.ok(screen.getAllByText("7d vs prior 7d").length >= 1));
  assert.ok(calls.some((c) => c.key === "GET /analytics/overview?days=14"));
});

test("dashboard hides approvals and analytics comparison from roles that lack the permissions", async () => {
  const calls = mockFetch({ ...me("requester", ["dashboard:read", "workflows:read"]), "GET /dashboard/summary": SUMMARY, "GET /dashboard/observability": OBS });
  render(h(AuthProvider, null, h(Dashboard)));
  await waitFor(() => assert.ok(screen.getByText("Completed today")));
  assert.equal(screen.queryByText(/waiting on a human/), null);
  assert.equal(screen.queryByRole("link", { name: /Review approvals/ }), null);
  assert.equal(screen.queryByRole("link", { name: /Start procurement/ }), null);
  assert.ok(!calls.some((c) => c.key.includes("/approvals") || c.key.includes("/analytics")));
});

test("dashboard shows an error with retry when the summary fails", async () => {
  mockFetch({ ...me("admin", ALL), "GET /dashboard/summary": status(500, { detail: "boom" }), "GET /dashboard/observability": OBS, "GET /approvals?*": APPROVALS });
  render(h(AuthProvider, null, h(Dashboard)));
  await waitFor(() => assert.ok(screen.getByText("Could not load the dashboard")));
  assert.ok(screen.getByRole("button", { name: "Retry" }));
});

test("dashboard shows empty states with nothing running", async () => {
  mockFetch({ ...me("requester", ["dashboard:read"]), "GET /dashboard/summary": { ...SUMMARY, throughput: SUMMARY.throughput.map((t) => ({ ...t, completed: 0 })), active: [], recent_activity: [], integrations: [] }, "GET /dashboard/observability": { ...OBS, workflow_execution: { completed: 0, failed: 0 } } });
  render(h(AuthProvider, null, h(Dashboard)));
  await waitFor(() => assert.ok(screen.getByText("Nothing in flight")));
  assert.ok(screen.getByText("No activity yet"));
  assert.ok(screen.getByText("No completions in the last 7 days"));
});

test("analytics compares with the previous period and sends the function filter and custom range", async () => {
  const calls = mockFetch({
    "GET /functions": [{ key: "procurement", name: "Procurement", status: "active" }],
    "GET /analytics/overview?*": (init) => ov(30),
  });
  // Answer with the window that was asked for, so the page's stale-data check passes.
  globalThis.fetch = ((orig) => async (url, init) => {
    const m = String(url).match(/overview\?days=(\d+)(?:&function=(\w+))?/);
    if (!m) return orig(url, init);
    calls.push({ key: `GET ${String(url).replace(/^\/api/, "")}` });
    const d = Number(m[1]);
    const body = d === 60 ? ov(60, { volume: { started: 30, completed: 20, failed: 4, cancelled: 0, in_progress: 0 } }) : ov(d, { function: m[2] || null });
    return { ok: true, status: 200, json: async () => body };
  })(globalThis.fetch);
  render(h(Analytics));
  await waitFor(() => assert.ok(screen.getByText("Trend comparison")));
  await waitFor(() => assert.ok(screen.getByText("Last 30 days against the 30 days before")));
  assert.ok(calls.some((c) => c.key === "GET /analytics/overview?days=60"));

  fireEvent.change(screen.getByLabelText("Business function"), { target: { value: "procurement" } });
  await waitFor(() => assert.ok(calls.some((c) => c.key === "GET /analytics/overview?days=30&function=procurement")));

  fireEvent.click(screen.getByRole("button", { name: "Custom" }));
  fireEvent.change(screen.getByLabelText("Custom range in days"), { target: { value: "999" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  assert.ok(screen.getByText(/whole number of days from 1 to 365/));
  fireEvent.change(screen.getByLabelText("Custom range in days"), { target: { value: "200" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  await waitFor(() => assert.ok(calls.some((c) => c.key === "GET /analytics/overview?days=200&function=procurement")));
  await waitFor(() => assert.ok(screen.getByText(/Previous-period comparison is available for ranges up to 182 days/)));
});

test("analytics shows an error with retry and an empty state", async () => {
  mockFetch({ "GET /functions": [], "GET /analytics/overview?*": status(500, { detail: "down" }) });
  render(h(Analytics));
  await waitFor(() => assert.ok(screen.getByText("Could not load analytics")));
  assert.ok(screen.getByRole("button", { name: "Retry" }));
  cleanup();
  mockFetch({ "GET /functions": [], "GET /analytics/overview?*": (init) => ov(30, { volume: { started: 0, completed: 0, failed: 0, cancelled: 0, in_progress: 0 } }) });
  render(h(Analytics));
  await waitFor(() => assert.ok(screen.getByText(/No workflows in the last 30 days/)));
});
