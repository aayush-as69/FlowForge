"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Store } from "lucide-react";
import { Async, Badge, Button, Card, ConfirmDialog, EmptyState, PageHeader, ProgressBar, SearchInput, Segmented, thCls, useToast } from "@/components/ui";
import { inr } from "@/lib/format";

export default function Vendors() {
  const { can } = useAuth();
  const state = useApi("/vendors");
  const [error, setError] = useState(null);
  const toast = useToast();
  const [find, setFind] = useState("");
  const [view, setView] = useState("all");
  const [confirm, setConfirm] = useState(null);
  async function toggle(v, field) {
    setError(null);
    try { await api(`/vendors/${v.id}`, { method: "PATCH", body: { [field]: !v[field] } }); await state.reload(); toast(`${v.name} updated.`, { tone: "success" }); } catch (e) { setError(e.message); }
  }
  return (
    <>
      <PageHeader title="Vendor database" subtitle="Approved vendors, catalog prices and historical performance used by vendor evaluation and the price-anomaly check." />
      {error && <div role="alert" className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      <ConfirmDialog open={!!confirm} tone="danger" title={confirm ? `Revoke approval for ${confirm.name}?` : ""} description="Unapproved vendors are excluded from vendor evaluation until approved again." confirmLabel="Revoke approval" onCancel={() => setConfirm(null)} onConfirm={() => { const v = confirm; setConfirm(null); toggle(v, "approved"); }} />
      <Card>
        <Async state={state} skeletonRows={5}>
          {(all) => { const needle = find.trim().toLowerCase();
            const vendors = all.filter((v) => (view === "all" || (view === "approved" ? v.approved : !v.approved)) && (!needle || `${v.name} ${v.categories.join(" ")}`.toLowerCase().includes(needle)));
            return (<>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-3">
              <Segmented label="Approval" value={view} onChange={setView} options={[["all", "All", all.length], ["approved", "Approved", all.filter((v) => v.approved).length], ["unapproved", "Unapproved", all.filter((v) => !v.approved).length]]} />
              <SearchInput className="w-60" value={find} onChange={setFind} placeholder="Search vendor or category" label="Search vendors" />
            </div>
            {!vendors.length ? <EmptyState icon={<Store className="size-4" />} title="No vendors match" hint="Clear the search or switch the approval filter." /> :
            <div className="overflow-x-auto"><table className="w-full min-w-[900px] text-left text-sm">
              <thead className="bg-slate-50"><tr>{["Vendor", "Status", "Laptop quote", "vs history", "Delivery", "Rating", "Warranty", "Reliability", "Compliance", "Categories", ""].map((h) => <th key={h} className={thCls}>{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">{vendors.map((v) => {
                const q = v.catalog.laptop, h = v.historical_avg.laptop;
                const delta = q && h ? Math.round(((q - h) / h) * 1000) / 10 : null;
                return (
                  <tr key={v.id} className="transition-colors hover:bg-slate-50/70">
                    <td className="px-3 py-2.5 font-medium">{v.name}{v.notes && <div className="text-[11px] font-normal text-red-600">{v.notes}</div>}</td>
                    <td className="px-3 py-2.5"><div className="flex flex-col items-start gap-1"><Badge tone={v.approved ? "green" : "red"}>{v.approved ? "Approved" : "Unapproved"}</Badge><Badge tone={v.available ? "slate" : "amber"}>{v.available ? "Available" : "Unavailable"}</Badge></div></td>
                    <td className="tnum px-3 py-2.5">{inr(q)}</td><td className={`tnum px-3 py-2.5 ${delta > 15 ? "font-semibold text-amber-700" : ""}`}>{delta === null ? "—" : `${delta > 0 ? "+" : ""}${delta}%`}</td>
                    <td className="tnum px-3 py-2.5">{v.delivery_days} d</td><td className="tnum px-3 py-2.5">{v.rating}</td><td className="tnum px-3 py-2.5">{v.warranty_years} yr</td><td className="px-3 py-2.5"><div className="w-20"><span className="tnum text-xs">{v.reliability_score}%</span><ProgressBar value={v.reliability_score} tone={v.reliability_score >= 85 ? "green" : "amber"} label="Reliability" className="mt-1" /></div></td><td className="px-3 py-2.5"><div className="w-20"><span className="tnum text-xs">{v.compliance_score}%</span><ProgressBar value={v.compliance_score} tone={v.compliance_score >= 85 ? "green" : "amber"} label="Compliance" className="mt-1" /></div></td>
                    <td className="px-3 py-2.5 text-xs text-slate-500">{v.categories.join(", ")}</td>
                    <td className="px-3 py-2.5">{can("vendors:write") && <div className="flex gap-1"><Button size="sm" onClick={() => (v.approved ? setConfirm(v) : toggle(v, "approved"))}>{v.approved ? "Revoke" : "Approve"}</Button><Button size="sm" variant="ghost" onClick={() => toggle(v, "available")}>{v.available ? "Mark out" : "Mark in"}</Button></div>}</td>
                  </tr>
                );
              })}</tbody></table></div>}</>); }}
        </Async>
      </Card>
    </>
  );
}
