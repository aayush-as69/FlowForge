"use client";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Async, Card, CardHeader, Kv } from "@/components/ui";
import { ConfirmForm, InvoiceForm } from "@/components/OrderForms";
import { fmtDate, inr } from "@/lib/format";

const Notice = ({ tone = "slate", children }) => (
  <p role="status" className={`rounded-md border px-3 py-2.5 text-sm ${tone === "green" ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-slate-200 bg-slate-50 text-slate-700"}`}>{children}</p>
);

function Answer({ order, post }) {
  const c = order.confirmation;
  if (order.cancelled) return <Notice>{order.buyer} has cancelled this order. Please do not ship it.</Notice>;
  if (c?.status === "declined") return <Notice>You declined this order: {c.note}</Notice>;
  if (order.can_confirm) return (
    <Card>
      <CardHeader title="Can you supply this order?" subtitle={`${order.buyer} is waiting for your answer.`} />
      <div className="p-4"><ConfirmForm required={order.required_date && fmtDate(order.required_date)} onConfirm={post("confirm")} onDecline={post("decline")} /></div>
    </Card>
  );
  return c && <Notice tone="green">You confirmed delivery on {fmtDate(c.eta_date)}{c.reference ? ` (reference ${c.reference})` : ""}.</Notice>;
}

function Invoice({ order, post }) {
  const inv = order.invoice;
  return (
    <>
      {inv && <Notice tone="green">Invoice {inv.invoice_number} for {inr(inv.total)} received.</Notice>}
      {order.can_invoice && (
        <Card>
          <CardHeader title={inv ? "Send a corrected invoice" : "Send your invoice"} subtitle={inv ? "It replaces the one above." : "It is matched against the order and the delivery."} />
          <div className="p-4"><InvoiceForm key={inv?.invoice_number} order={order} onSubmit={post("invoice")} /></div>
        </Card>
      )}
    </>
  );
}

export default function VendorPage() {
  const { token } = useParams();
  const state = useApi(`/vendor-portal/${token}`);
  const post = (action) => async (body) => {
    await api(`/vendor-portal/${token}/${action}`, { method: "POST", body });
    await state.reload();
  };
  return (
    <main className="mx-auto min-h-screen max-w-2xl px-4 py-8 sm:py-12">
      <Async state={state} skeletonRows={6}>
        {(order) => (
          <div className="space-y-4">
            <header>
              <p className="text-sm text-slate-500">{order.buyer} → {order.vendor}</p>
              <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Purchase order {order.po_number}</h1>
            </header>
            <Card>
              <dl className="divide-y divide-slate-100 px-4 py-1">
                <Kv label="Item">{order.item}</Kv>
                <Kv label="Quantity">{order.quantity}</Kv>
                <Kv label="Unit price">{inr(order.unit_price)}</Kv>
                <Kv label="Total">{inr(order.total)}</Kv>
                {order.required_date && <Kv label="Needed by">{fmtDate(order.required_date)}</Kv>}
              </dl>
            </Card>
            <Answer order={order} post={post} />
            <Invoice order={order} post={post} />
            <p className="text-xs text-slate-500">Anyone with this link can answer for {order.vendor}, so please keep it private. Sent with FlowForge.</p>
          </div>
        )}
      </Async>
    </main>
  );
}
