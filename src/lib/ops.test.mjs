import test from "node:test";
import assert from "node:assert/strict";
import { inDateRange, elapsed, progressPct, vendorDelta, scoreTone, filterVendors, groupPolicies, integrationState, filterIntegrations, validateProcurementForm, failureRate, monogram, envHelpFor, isNative } from "./ops.js";

test("inDateRange honours the range and treats zone-less timestamps as UTC", () => {
  const now = Date.parse("2026-12-06T12:00:00Z");
  assert.equal(inDateRange("2026-12-06T11:00:00", "1d", now), true);
  assert.equal(inDateRange("2026-12-01T11:00:00", "1d", now), false);
  assert.equal(inDateRange("2026-12-01T11:00:00", "7d", now), true);
  assert.equal(inDateRange("2020-01-01T00:00:00", "", now), true);
  assert.equal(inDateRange(null, "7d", now), false);
});

test("elapsed and progressPct", () => {
  assert.equal(elapsed("2026-01-01T00:00:00Z", "2026-01-01T00:02:05Z"), "2m 5s");
  assert.equal(elapsed("2026-01-01T00:00:00Z", "2026-01-01T00:00:09Z"), "9s");
  assert.equal(elapsed(null, "x"), "—");
  assert.equal(progressPct({ done: 3, total: 12 }), 25);
  assert.equal(progressPct({ done: 0, total: 0 }), 0);
});

const V = [
  { id: 1, name: "Acme IT", approved: true, available: true, categories: ["laptop"], catalog: { laptop: 90000 }, historical_avg: { laptop: 80000 }, contact_email: "a@acme.test" },
  { id: 2, name: "Shady Co", approved: false, available: false, categories: ["monitor"], catalog: {}, historical_avg: {} },
];
test("vendor helpers", () => {
  assert.equal(vendorDelta(V[0]), 12.5);
  assert.equal(vendorDelta(V[1]), null);
  assert.equal(scoreTone(95), "green"); assert.equal(scoreTone(80), "amber"); assert.equal(scoreTone(10), "red");
  assert.deepEqual(filterVendors(V, { status: "unapproved" }).map((v) => v.id), [2]);
  assert.deepEqual(filterVendors(V, { status: "unavailable" }).map((v) => v.id), [2]);
  assert.deepEqual(filterVendors(V, { q: "LAPTOP" }).map((v) => v.id), [1]);
  assert.deepEqual(filterVendors(V, { q: "a@acme" }).map((v) => v.id), [1]);
});

test("groupPolicies orders categories, filters by state and search", () => {
  const P = [{ id: 1, name: "Cap", description: "x", category: "decision", enabled: true }, { id: 2, name: "Budget cap", description: "y", category: "budget", enabled: false }, { id: 3, name: "Odd", description: "", category: "zzz", enabled: true }];
  assert.deepEqual(groupPolicies(P).map((g) => g.category), ["budget", "decision", "zzz"]);
  assert.deepEqual(groupPolicies(P, { state: "active" }).map((g) => g.category), ["decision", "zzz"]);
  assert.deepEqual(groupPolicies(P, { q: "budget" }).map((g) => g.items[0].id), [2]);
  assert.equal(groupPolicies(P)[1].title, "Decision engine (autonomy levels)");
});

test("integration state distinguishes live, simulated, degraded and disconnected", () => {
  assert.equal(integrationState({ status: "connected", mode: "live" }).key, "live");
  assert.equal(integrationState({ status: "connected", mode: "mock" }).key, "simulated");
  assert.equal(integrationState({ status: "degraded", mode: "mock" }).key, "degraded");
  assert.equal(integrationState({ status: "disconnected", mode: "live" }).key, "disconnected");
  const L = [{ name: "ERP", provider: "SAP", description: "", status: "connected", mode: "mock" }, { name: "Mail", provider: "SMTP", description: "", status: "disconnected", mode: "mock" }];
  assert.deepEqual(filterIntegrations(L, { state: "disconnected" }).map((i) => i.name), ["Mail"]);
  assert.deepEqual(filterIntegrations(L, { q: "sap" }).map((i) => i.name), ["ERP"]);
  assert.equal(failureRate({ calls_total: 40, failures_total: 5 }), 12.5);
  assert.equal(failureRate({ calls_total: 0, failures_total: 0 }), 0);
  assert.equal(monogram("Vendor Database"), "VD");
  assert.ok(envHelpFor("email").vars.some(([k]) => k === "SMTP_HOST"));
  assert.equal(envHelpFor("erp"), null);
  const resend = envHelpFor("email").vars.find(([k]) => k === "RESEND_API_KEY");
  assert.ok(resend && resend[2] === true); // the HTTPS email path is documented and marked as the switch to live
});

test("isNative recognises live systems of record, not live third-party services", () => {
  assert.equal(isNative({ mode: "live", provider: "FlowForge ERP (system of record)" }), true);
  assert.equal(isNative({ mode: "live", provider: "Resend (HTTPS email API)" }), false);
  assert.equal(isNative({ mode: "mock", provider: "FlowForge ERP (system of record)" }), false);
  assert.equal(isNative({ mode: "live" }), false);
});

test("validateProcurementForm", () => {
  assert.deepEqual(validateProcurementForm({ item: "Laptop", quantity: 2, budget: 1000 }), {});
  const e = validateProcurementForm({ item: " ", quantity: 0, budget: "" });
  assert.deepEqual(Object.keys(e).sort(), ["budget", "item", "quantity"]);
  assert.ok(validateProcurementForm({ item: "x", quantity: 5000, budget: 1 }).quantity);
  assert.ok(validateProcurementForm({ item: "x", quantity: 1.5, budget: 1 }).quantity);
});
