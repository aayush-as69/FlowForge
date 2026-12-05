import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { renderToStaticMarkup as html } from "react-dom/server";
import { Async, Avatar, Badge, Button, ConfirmDialog, Delta, EmptyState, ErrorState, Field, Modal, PageHeader, Pager, SearchInput, Stat, StatusBadge, cn } from "./ui.jsx";

test("cn drops falsy classes", () => {
  assert.equal(cn("a", false, null, undefined, "b"), "a b");
});

test("Badge renders its tone and children", () => {
  const out = html(h(Badge, { tone: "green" }, "Verified"));
  assert.match(out, /Verified/);
  assert.match(out, /emerald/);
});

test("StatusBadge falls back to the raw status for unknown values", () => {
  assert.match(html(h(StatusBadge, { status: "something_new" })), /something_new/);
});

test("Button is disabled and marked busy while loading", () => {
  const out = html(h(Button, { loading: true }, "Save"));
  assert.match(out, /disabled/);
  assert.match(out, /Save/);
});

test("PageHeader shows title, subtitle and actions", () => {
  const out = html(h(PageHeader, { title: "Audit trail", subtitle: "What happened", actions: h("span", null, "ACTION") }));
  for (const t of ["Audit trail", "What happened", "ACTION"]) assert.match(out, new RegExp(t));
});

test("ErrorState offers Retry only when it is useful", () => {
  const withRetry = html(h(ErrorState, { error: new Error("boom"), onRetry() {} }));
  assert.match(withRetry, /boom/);
  assert.match(withRetry, /<button[^>]*>Retry<\/button>/);
  assert.doesNotMatch(html(h(ErrorState, { error: new Error("boom") })), /<button/);
  const forbidden = Object.assign(new Error("no"), { status: 403 });
  const out = html(h(ErrorState, { error: forbidden, onRetry() {} }));
  assert.match(out, /does not have access/);
  assert.doesNotMatch(out, /<button/);
});

test("EmptyState renders hint text", () => {
  assert.match(html(h(EmptyState, { title: "Nothing here", hint: "Try another filter" })), /Try another filter/);
});

test("Field shows its error message", () => {
  assert.match(html(h(Field, { label: "Budget", error: "must be positive" }, h("input"))), /must be positive/);
});

test("Pager renders nothing without results and disables the edges", () => {
  const noop = () => {};
  assert.equal(html(h(Pager, { page: 1, pages: 0, total: 0, onPage: noop })), "");
  const single = html(h(Pager, { page: 1, pages: 1, total: 3, onPage: noop }));
  assert.equal((single.match(/disabled=""/g) || []).length, 2);
  const middle = html(h(Pager, { page: 2, pages: 4, total: 80, onPage: noop }));
  assert.match(middle, /80 total/);
  assert.match(middle, /Page 2 of 4/);
  assert.doesNotMatch(middle, /disabled=""/);
});

test("Async renders loading, error, empty and data states", () => {
  const child = (d) => h("p", null, `got ${d.items.length}`);
  const loading = html(h(Async, { state: { data: null, error: null, loading: true } }, child));
  assert.doesNotMatch(loading, /got/);
  assert.match(html(h(Async, { state: { data: null, error: new Error("nope"), loading: false } }, child)), /nope/);
  const empty = Object.assign((d) => !d.items.length, { element: h("i", null, "EMPTY") });
  assert.match(html(h(Async, { state: { data: { items: [] }, error: null, loading: false }, empty }, child)), /EMPTY/);
  assert.match(html(h(Async, { state: { data: { items: [1, 2] }, error: null, loading: false }, empty }, child)), /got 2/);
});

test("Delta shows direction and colours it by whether the change is good news", () => {
  const up = html(h(Delta, { pct: 12.4, label: "vs yesterday" }));
  assert.match(up, /\+12%/);
  assert.match(up, /emerald/);
  assert.match(up, /vs yesterday/);
  assert.match(html(h(Delta, { pct: -30 })), /text-red-600/);
  assert.match(html(h(Delta, { pct: 20, good: false })), /text-red-600/); // more failures is bad even though it went up
  assert.match(html(h(Delta, { pct: 0 })), /0%/);
  assert.equal(html(h(Delta, { pct: null })), "");
  assert.equal(html(h(Delta, { pct: Number.NaN })), "");
});

test("Stat renders its value, hint and optional change", () => {
  const out = html(h(Stat, { label: "Completed today", value: 9, hint: "128 all-time", delta: { pct: 50, label: "vs yesterday" } }));
  for (const t of ["Completed today", "128 all-time", "\\+50%"]) assert.match(out, new RegExp(t));
  assert.doesNotMatch(html(h(Stat, { label: "X", value: 1 })), /vs yesterday/);
});

test("Modal renders nothing when closed and an accessible dialog when open", () => {
  assert.equal(html(h(Modal, { open: false, title: "Hidden" }, "body")), "");
  const out = html(h(Modal, { open: true, title: "Reject request", description: "This cannot be undone", footer: h("button", null, "Go") }, "Details"));
  assert.match(out, /role="dialog"/);
  assert.match(out, /aria-modal="true"/);
  for (const t of ["Reject request", "This cannot be undone", "Details", "Go"]) assert.match(out, new RegExp(t));
});

test("ConfirmDialog offers a cancel and a confirm action", () => {
  const out = html(h(ConfirmDialog, { open: true, title: "Delete?", confirmLabel: "Delete", tone: "danger", onConfirm() {}, onCancel() {} }));
  assert.match(out, />Cancel</);
  assert.match(out, />Delete</);
});

test("SearchInput is labelled for assistive tech and shows its value", () => {
  const out = html(h(SearchInput, { value: "laptop", onChange() {}, label: "Search workflows" }));
  assert.match(out, /aria-label="Search workflows"/);
  assert.match(out, /value="laptop"/);
});

test("Avatar shows up to two initials and a fallback", () => {
  assert.match(html(h(Avatar, { name: "Rita Sharma Kumar" })), />RS</);
  assert.match(html(h(Avatar, { name: "" })), />\?</);
});
