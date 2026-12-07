"use client";
import { useCallback, useState } from "react";
import { Mail, ShieldCheck, ShieldX, Star, Truck } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Avatar, Badge, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Progress, SearchInput, Segmented, Stat, cn } from "@/components/ui";
import { Modal, useToast } from "@/components/overlay";
import { inr, titleCase } from "@/lib/format";
import { filterVendors, scoreTone, vendorDelta } from "@/lib/ops";

function Rating({ value }) {
  return <span className="tnum inline-flex items-center gap-1"><Star className="size-3.5 fill-amber-400 text-amber-400" aria-hidden />{Number(value).toFixed(1)}</span>;
}

function ScoreBar({ value, label }) {
  return (
    <div className="flex w-28 items-center gap-2">
      <Progress value={value} tone={scoreTone(value)} label={label} />
      <span className="tnum w-9 text-right text-xs text-slate-600">{value}%</span>
    </div>
  );
}

function StatusPills({ v }) {
  return (
    <div className="flex flex-wrap gap-1">
      <Badge tone={v.approved ? "green" : "red"}>{v.approved ? <ShieldCheck className="size-3" aria-hidden /> : <ShieldX className="size-3" aria-hidden />}{v.approved ? "Approved" : "Unapproved"}</Badge>
      {!v.available && <Badge tone="amber">Unavailable</Badge>}
    </div>
  );
}

function Profile({ v, canWrite, busy, onToggle }) {
  const cats = Object.keys({ ...v.catalog, ...v.historical_avg });
  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <Avatar name={v.name} className="size-11 text-sm" />
        <div className="min-w-0 flex-1">
          <StatusPills v={v} />
          {v.contact_email && <a href={`mailto:${v.contact_email}`} className="mt-1.5 inline-flex items-center gap-1.5 text-sm text-accent-700 hover:underline"><Mail className="size-3.5" aria-hidden />{v.contact_email}</a>}
        </div>
      </div>
      {v.notes && <div role="note" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{v.notes}</div>}
      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg bg-slate-50 p-3"><div className="text-lg font-semibold"><Rating value={v.rating} /></div><div className="text-[11px] text-slate-500">rating</div></div>
        <div className="rounded-lg bg-slate-50 p-3"><div className="tnum text-lg font-semibold">{v.delivery_days} d</div><div className="text-[11px] text-slate-500">delivery</div></div>
        <div className="rounded-lg bg-slate-50 p-3"><div className="tnum text-lg font-semibold">{v.warranty_years} yr</div><div className="text-[11px] text-slate-500">warranty</div></div>
      </div>
      <div className="space-y-2.5">
        {[["Reliability", v.reliability_score], ["Compliance", v.compliance_score]].map(([l, n]) => (
          <div key={l}><div className="mb-1 flex justify-between text-xs"><span className="font-medium text-slate-700">{l}</span><span className="tnum text-slate-500">{n}%</span></div><Progress value={n} tone={scoreTone(n)} label={`${v.name} ${l.toLowerCase()}`} /></div>
        ))}
      </div>
      <div>
        <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Categories</h3>
        <div className="flex flex-wrap gap-1">{v.categories.map((c) => <Badge key={c} tone="blue">{titleCase(c)}</Badge>)}</div>
      </div>
      <div>
        <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Catalog price vs history</h3>
        {cats.length === 0 ? <p className="text-sm text-slate-500">No catalog prices on file.</p> : (
          <div className="overflow-x-auto rounded-md ring-1 ring-inset ring-slate-200">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500"><tr><th className="px-3 py-1.5 font-medium">Category</th><th className="px-3 py-1.5 text-right font-medium">Quote</th><th className="px-3 py-1.5 text-right font-medium">Hist. avg</th><th className="px-3 py-1.5 text-right font-medium">Δ</th></tr></thead>
              <tbody className="divide-y divide-slate-100">{cats.map((c) => { const d = vendorDelta(v, c); return (
                <tr key={c}><td className="px-3 py-1.5">{titleCase(c)}</td><td className="tnum px-3 py-1.5 text-right">{inr(v.catalog[c])}</td><td className="tnum px-3 py-1.5 text-right">{inr(v.historical_avg[c])}</td>
                  <td className={cn("tnum px-3 py-1.5 text-right", d > 15 && "font-semibold text-amber-700")}>{d === null ? "—" : `${d > 0 ? "+" : ""}${d}%`}</td></tr>); })}</tbody>
            </table>
          </div>
        )}
      </div>
      {canWrite && (
        <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4">
          <Button variant={v.approved ? "danger" : "primary"} loading={busy === "approved"} onClick={() => onToggle(v, "approved")}>{v.approved ? "Revoke approval" : "Approve vendor"}</Button>
          <Button loading={busy === "available"} onClick={() => onToggle(v, "available")}>{v.available ? "Mark unavailable" : "Mark available"}</Button>
        </div>
      )}
    </div>
  );
}

export default function Vendors() {
  const { can } = useAuth();
  const toast = useToast();
  const state = useApi("/vendors");
  const [error, setError] = useState(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const [openId, setOpenId] = useState(null);
  const [busy, setBusy] = useState(null);
  const canWrite = can("vendors:write");
  const closeProfile = useCallback(() => setOpenId(null), []);

  async function toggle(v, field) {
    setError(null); setBusy(field);
    try {
      await api(`/vendors/${v.id}`, { method: "PATCH", body: { [field]: !v[field] } });
      await state.reload();
      toast.success(`${v.name}: ${field === "approved" ? (v.approved ? "approval revoked" : "approved") : (v.available ? "marked unavailable" : "marked available")}.`);
    } catch (e) { setError(e.message); toast.error(e.message); } finally { setBusy(null); }
  }

  const columns = [
    { key: "name", header: "Vendor", sort: (v) => v.name.toLowerCase(), render: (v) => (
      <div className="flex min-w-44 items-center gap-2.5"><Avatar name={v.name} /><div className="min-w-0"><div className="font-medium text-slate-900">{v.name}</div>{v.notes && <div className="max-w-56 truncate text-[11px] text-red-600" title={v.notes}>{v.notes}</div>}</div></div>) },
    { key: "status", header: "Status", sort: (v) => Number(v.approved) * 2 + Number(v.available), render: (v) => <StatusPills v={v} /> },
    { key: "quote", header: "Laptop quote", align: "right", sort: (v) => v.catalog.laptop ?? 0, render: (v) => inr(v.catalog.laptop) },
    { key: "delta", header: "vs history", align: "right", sort: (v) => vendorDelta(v) ?? -999, render: (v) => { const d = vendorDelta(v); return <span className={cn(d > 15 && "font-semibold text-amber-700")}>{d === null ? "—" : `${d > 0 ? "+" : ""}${d}%`}</span>; } },
    { key: "rating", header: "Rating", sort: (v) => v.rating, render: (v) => <Rating value={v.rating} /> },
    { key: "delivery", header: "Delivery", align: "right", sort: (v) => v.delivery_days, render: (v) => <span className="inline-flex items-center gap-1"><Truck className="size-3.5 text-slate-400" aria-hidden />{v.delivery_days} d</span> },
    { key: "reliability", header: "Reliability", sort: (v) => v.reliability_score, render: (v) => <ScoreBar value={v.reliability_score} label={`${v.name} reliability`} /> },
    { key: "compliance", header: "Compliance", sort: (v) => v.compliance_score, render: (v) => <ScoreBar value={v.compliance_score} label={`${v.name} compliance`} /> },
    { key: "view", header: "", render: (v) => <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); setOpenId(v.id); }} aria-label={`View ${v.name} profile`}>Profile</Button> },
  ];

  return (
    <>
      <PageHeader title="Vendor database" subtitle="Approved vendors, catalog prices and historical performance used by vendor evaluation and the price-anomaly check." />
      {error && <div role="alert" className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      <Async state={state} skeletonRows={6} empty={Object.assign((d) => !d.length, { element: <Card><EmptyState title="No vendors yet" hint="Vendors are added through the seed data or the API." /></Card> })}>
        {(vendors) => {
          const rows = filterVendors(vendors, { q, status });
          const open = vendors.find((v) => v.id === openId);
          const count = (f) => vendors.filter(f).length;
          return (
            <>
              <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Vendors" value={vendors.length} />
                <Stat label="Approved" value={count((v) => v.approved)} tone="green" />
                <Stat label="Unapproved" value={count((v) => !v.approved)} tone={count((v) => !v.approved) ? "red" : "slate"} />
                <Stat label="Unavailable" value={count((v) => !v.available)} tone={count((v) => !v.available) ? "amber" : "slate"} />
              </div>
              <FilterBar>
                <SearchInput className="w-full sm:w-64" value={q} onChange={setQ} placeholder="Search name, category or email" label="Search vendors" />
                <div className="max-w-full overflow-x-auto"><Segmented label="Vendor status" value={status} onChange={setStatus} options={[
                  { key: "all", label: "All", count: vendors.length }, { key: "approved", label: "Approved", count: count((v) => v.approved) },
                  { key: "unapproved", label: "Unapproved", count: count((v) => !v.approved) }, { key: "unavailable", label: "Unavailable", count: count((v) => !v.available) }]} /></div>
              </FilterBar>
              <Card>
                <DataTable columns={columns} rows={rows} onRowClick={(v) => setOpenId(v.id)}
                  empty={<EmptyState title="No vendors match" hint="Try a different search or status filter." action={<Button size="sm" onClick={() => { setQ(""); setStatus("all"); }}>Clear filters</Button>} />} />
              </Card>
              <Modal open={Boolean(open)} onClose={closeProfile} title={open?.name || "Vendor"} description="Vendor profile" size="lg">
                {open && <Profile v={open} canWrite={canWrite} busy={busy} onToggle={toggle} />}
              </Modal>
            </>
          );
        }}
      </Async>
    </>
  );
}
