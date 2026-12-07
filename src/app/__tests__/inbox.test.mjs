import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Audit from "../(app)/audit/page.jsx";
import Exceptions from "../(app)/exceptions/page.jsx";
import ActionCenter from "../(app)/action-center/page.jsx";
import Approvals from "../(app)/approvals/page.jsx";
import { ToastProvider } from "../../components/overlay.jsx";
import { mockFetch } from "../../test/helpers.mjs";

afterEach(cleanup);
const wrap = (el) => h(ToastProvider, null, el);
const ev = (id, action, extra = {}) => ({ id, ts: "2026-12-01T10:00:00", workflow_id: 1, workflow_ref: "WF-1", actor_type: "ai", actor: "Agent", action, input: {}, output: {}, result: "ok", reason: "r", status: "applied", duration_ms: 3, ...extra });

test("audit category filter narrows rows client-side", async () => {
  mockFetch({ "GET /audit?*": { items: [ev(1, "auth.login"), ev(2, "policy.updated")], page: 1, pages: 1, total: 2 }, "GET /audit/verify": { ok: true, checked: 2, problem_count: 0 } });
  render(wrap(h(Audit)));
  await waitFor(() => assert.ok(screen.getByText("Auth Login")));
  fireEvent.change(screen.getByLabelText("Filter by category"), { target: { value: "policy" } });
  await waitFor(() => assert.equal(screen.queryByText("Auth Login"), null));
  assert.ok(screen.getByText("Policy Updated"));
});

test("audit export buttons are present", async () => {
  mockFetch({ "GET /audit?*": { items: [ev(1, "auth.login")], page: 1, pages: 1, total: 1 }, "GET /audit/verify": { ok: true, checked: 1, problem_count: 0 } });
  render(wrap(h(Audit)));
  await waitFor(() => assert.ok(screen.getByText("Export CSV")));
  assert.ok(screen.getByText("Export JSON"));
});

test("exceptions page shows derived severity and filters by search", async () => {
  const e = (id, code, extra) => ({ id, code, category: "data", message: `msg ${code}`, severity: "high", recoverable: false, status: "failed", attempts: 1, workflow_id: 1, workflow_ref: "WF-1", workflow_title: "T", detected_at: "2026-12-01T10:00:00", details: {}, resolution_trace: [], ...extra });
  mockFetch({ "GET /exceptions/summary": { failed: 2 }, "GET /exceptions?*": { items: [e(1, "ALPHA"), e(2, "BETA")], page: 1, pages: 1, total: 2 } });
  render(wrap(h(Exceptions)));
  await waitFor(() => assert.ok(screen.getByText("ALPHA")));
  fireEvent.change(screen.getByLabelText("Search exceptions"), { target: { value: "beta" } });
  await waitFor(() => assert.equal(screen.queryByText("ALPHA"), null));
  assert.ok(screen.getByText("BETA"));
});

test("action center and approvals render empty states", async () => {
  mockFetch({ "GET /action-center": { items: [], counts: { mine: 0, overdue: 0, approvals: 0, exceptions: 0, failed: 0 } }, "GET /approvals?*": { items: [], page: 1, pages: 1, total: 0, pending_total: 0 } });
  render(wrap(h(ActionCenter)));
  await waitFor(() => assert.ok(screen.getByText("All clear")));
  cleanup();
  render(wrap(h(Approvals)));
  await waitFor(() => assert.ok(screen.getByText("Nothing waiting on a human")));
});
