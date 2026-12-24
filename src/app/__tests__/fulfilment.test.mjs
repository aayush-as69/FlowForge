import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import FulfilmentPanel from "../../components/FulfilmentPanel.jsx";
import VendorPage from "../vendor/[token]/page.jsx";
import { ToastProvider } from "../../components/overlay.jsx";
import { mockFetch, status } from "../../test/helpers.mjs";

afterEach(cleanup);

const BASE = { po_number: "PO-2026-00001", ordered_quantity: 5, unit_price: 3000, total: 15000, confirmation: null, receipt: null, invoice: null,
  can_confirm: true, can_receive: false, can_invoice: false, vendor_path: "/vendor/1-abc" };
const panel = (f, reload = async () => {}) => render(h(ToastProvider, null, h(FulfilmentPanel, { workflowId: 7, fulfilment: { ...BASE, ...f }, reload })));

test("an unanswered order shows three waiting rows and no invented values", () => {
  panel({});
  assert.equal(screen.getAllByText("Waiting").length, 3);
  assert.ok(screen.getByText("Copy vendor link"));
  assert.equal(screen.queryByText("Record delivery"), null);
});

test("someone who may only receive goods records what arrived and never sees the vendor link", async () => {
  const calls = mockFetch({ "POST /workflows/7/goods-receipt": { ok: true } });
  let reloaded = 0;
  panel({ confirmation: { status: "confirmed", eta_date: "2026-12-28", source: "vendor_portal", recorded_by: "Bluepeak (vendor link)" },
    can_confirm: false, can_receive: true, vendor_path: null }, async () => { reloaded += 1; });
  assert.equal(screen.queryByText("Copy vendor link"), null);
  fireEvent.click(screen.getByText("Record delivery"));
  fireEvent.change(screen.getByLabelText(/Units received so far/), { target: { value: "4" } });
  fireEvent.click(screen.getAllByText("Record delivery").at(-1));
  await waitFor(() => assert.equal(reloaded, 1));
  assert.equal(calls[0].body.quantity, 4);
  assert.equal(calls[0].body.condition_ok, true);
});

const ORDER = { buyer: "FlowForge Demo", vendor: "Bluepeak", po_number: "PO-1", item: "Keyboards", quantity: 5, unit_price: 3000, total: 15000,
  required_date: null, cancelled: false, confirmation: null, invoice: null, can_confirm: true, can_invoice: false };

test("the vendor page asks for an answer first and shows a refused invoice's reason", async () => {
  let order = ORDER;
  mockFetch({ "GET /vendor-portal*": () => order, "POST /vendor-portal*": status(409, { detail: "Invoice number INV-1 has already been used" }) });
  render(h(VendorPage));
  await waitFor(() => assert.ok(screen.getByText("Can you supply this order?")));
  assert.equal(screen.queryByText("Send your invoice"), null);
  cleanup();
  order = { ...ORDER, can_confirm: false, can_invoice: true, confirmation: { status: "confirmed", eta_date: "2026-12-28" } };
  render(h(VendorPage));
  await waitFor(() => assert.ok(screen.getByText("Send your invoice")));
  fireEvent.change(screen.getByLabelText("Invoice number"), { target: { value: "INV-1" } });
  fireEvent.change(screen.getByLabelText(/Invoice total/), { target: { value: "15000" } });
  fireEvent.click(screen.getByText("Submit invoice"));
  await waitFor(() => assert.match(screen.getByRole("alert").textContent, /already been used/));
});

test("a cancelled order tells the vendor not to ship", async () => {
  mockFetch({ "GET /vendor-portal*": { ...ORDER, cancelled: true, can_confirm: false } });
  render(h(VendorPage));
  await waitFor(() => assert.ok(screen.getByText(/do not ship it/)));
});
