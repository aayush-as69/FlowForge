"use client";
import { useState } from "react";
import { Button, Field, inputCls } from "@/components/ui";
import { inr } from "@/lib/format";

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in the viewer's own time zone

function useSubmit(onSubmit) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  async function submit(body) {
    setBusy(true);
    setError(null);
    try { await onSubmit(body); } catch (e) { setError(e.message); }
    setBusy(false);
  }
  return { busy, error, submit };
}

const Problem = ({ children }) => (children ? <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{children}</p> : null);

/** The vendor's answer: a delivery date, or a refusal with a reason. */
export function ConfirmForm({ onConfirm, onDecline, required }) {
  const [declining, setDeclining] = useState(false);
  const [f, setF] = useState({ eta_date: "", reference: "", tracking: "", reason: "" });
  const { busy, error, submit } = useSubmit((body) => (declining ? onDecline(body) : onConfirm(body)));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  function send(e) {
    e.preventDefault();
    submit(declining ? { reason: f.reason } : { eta_date: f.eta_date, reference: f.reference || null, tracking: f.tracking || null });
  }
  return (
    <form onSubmit={send} className="space-y-3">
      {declining ? (
        <Field label="Why can’t the order be supplied?"><textarea className={inputCls.replace("h-9", "py-2")} rows={3} required minLength={3} maxLength={500} value={f.reason} onChange={set("reason")} /></Field>
      ) : (
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Delivery date" hint={required ? `Needed by ${required}` : undefined}><input className={inputCls} type="date" required min={today()} value={f.eta_date} onChange={set("eta_date")} /></Field>
          <Field label="Order reference (optional)"><input className={inputCls} maxLength={80} value={f.reference} onChange={set("reference")} /></Field>
          <Field label="Tracking number (optional)"><input className={inputCls} maxLength={80} value={f.tracking} onChange={set("tracking")} /></Field>
        </div>
      )}
      <Problem>{error}</Problem>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant={declining ? "danger" : "primary"} loading={busy}>{declining ? "Decline order" : "Confirm order"}</Button>
        <Button type="button" variant="ghost" onClick={() => setDeclining(!declining)}>{declining ? "Back" : "Can’t supply this"}</Button>
      </div>
    </form>
  );
}

/** Quantity and unit price start from the order; the total is typed in, because it has to be what the invoice says. */
export function InvoiceForm({ order, onSubmit, submitLabel = "Submit invoice" }) {
  const [f, setF] = useState({ invoice_number: "", quantity: String(order.quantity), unit_price: String(order.unit_price), total: "" });
  const { busy, error, submit } = useSubmit(onSubmit);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  function send(e) {
    e.preventDefault();
    submit({ invoice_number: f.invoice_number, quantity: Number(f.quantity), unit_price: Number(f.unit_price), total: Number(f.total) });
  }
  const number = (key, label, hint) => <Field label={label} hint={hint}><input className={inputCls} type="number" inputMode="numeric" required min={1} step={1} value={f[key]} onChange={set(key)} /></Field>;
  return (
    <form onSubmit={send} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Invoice number"><input className={inputCls} required maxLength={60} value={f.invoice_number} onChange={set("invoice_number")} /></Field>
        {number("quantity", "Quantity invoiced")}
        {number("unit_price", "Unit price (₹)")}
        {number("total", "Invoice total (₹)", `The order is for ${inr(order.total)}`)}
      </div>
      <Problem>{error}</Problem>
      <Button type="submit" variant="primary" loading={busy}>{submitLabel}</Button>
    </form>
  );
}

export function ReceiptForm({ ordered, onSubmit }) {
  const [f, setF] = useState({ quantity: "", received_on: today(), condition_ok: true, note: "" });
  const { busy, error, submit } = useSubmit(onSubmit);
  function send(e) {
    e.preventDefault();
    submit({ quantity: Number(f.quantity), received_on: f.received_on, condition_ok: f.condition_ok, note: f.note || null });
  }
  return (
    <form onSubmit={send} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Units received so far" hint={`${ordered} ordered`}><input className={inputCls} type="number" inputMode="numeric" required min={0} step={1} value={f.quantity} onChange={(e) => setF({ ...f, quantity: e.target.value })} /></Field>
        <Field label="Received on"><input className={inputCls} type="date" required max={today()} value={f.received_on} onChange={(e) => setF({ ...f, received_on: e.target.value })} /></Field>
      </div>
      <label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={!f.condition_ok} onChange={(e) => setF({ ...f, condition_ok: !e.target.checked })} /> Something is damaged or wrong</label>
      <Field label={f.condition_ok ? "Note (optional)" : "What is wrong?"}><input className={inputCls} required={!f.condition_ok} maxLength={500} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
      <Problem>{error}</Problem>
      <Button type="submit" variant="primary" loading={busy}>Record delivery</Button>
    </form>
  );
}
