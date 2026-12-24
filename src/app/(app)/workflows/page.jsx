"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useApi } from "@/lib/hooks";
import { Async, Badge, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Pager, SearchInput, Segmented, Select, StatusBadge, cn } from "@/components/ui";
import { inr, relTime, titleCase } from "@/lib/format";
import { DATE_RANGES, elapsed, inDateRange, progressPct } from "@/lib/ops";

const STATUSES = [["", "All"], ["active", "Active"], ["waiting_human", "Needs a person"], ["waiting_external", "Waiting for vendor"], ["completed", "Completed"], ["failed", "Failed"], ["cancelled", "Cancelled"]];

function ProgressCell({ w }) {
  const pct = progressPct(w.progress);
  const tone = w.status === "failed" ? "bg-red-500" : w.status === "completed" ? "bg-emerald-500" : w.status === "waiting_human" ? "bg-amber-500" : "bg-accent-500";
  return (
    <div className="min-w-28">
      <div className="flex items-center gap-2">
        <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${w.ref} progress`}><div className={cn("h-full rounded-full transition-[width] duration-300 ease-[var(--ease-out)]", tone)} style={{ width: `${pct}%` }} /></div>
        <span className="tnum text-xs text-slate-500">{w.progress.done}/{w.progress.total}</span>
      </div>
      {w.status !== "completed" && w.current_step && <div className="mt-0.5 text-xs text-slate-500">{titleCase(w.current_step)}</div>}
    </div>
  );
}

function List() {
  const params = useSearchParams();
  const router = useRouter();
  const [status, setStatus] = useState(params.get("status") || "");
  const [fn, setFn] = useState(params.get("function") || "");
  const [range, setRange] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => { const t = setTimeout(() => { setQuery(q.trim()); setPage(1); }, 300); return () => clearTimeout(t); }, [q]);

  const fns = useApi("/functions");
  const fnOptions = [{ value: "", label: "All functions" }, ...((fns.data || []).map((f) => ({ value: f.key, label: f.name })))];
  // The API has no date filter, so a date range loads the newest 100 and filters them here.
  const byDate = Boolean(range);
  const qs = new URLSearchParams({ page: byDate ? 1 : page, page_size: byDate ? 100 : 15 });
  if (status) qs.set("status", status);
  if (fn) qs.set("function", fn);
  if (query) qs.set("q", query);
  const state = useApi(`/workflows?${qs}`, { interval: 5000 });
  const filtered = useMemo(() => (state.data ? state.data.items.filter((w) => inDateRange(w.created_at, range)) : []), [state.data, range]);
  const anyFilter = status || fn || range || query;
  const reset = () => { setStatus(""); setFn(""); setRange(""); setQ(""); setQuery(""); setPage(1); };

  const columns = [
    { key: "title", header: "Workflow", sort: (w) => w.title.toLowerCase(), render: (w) => (
      <Link href={`/workflows/${w.id}`} className="group block min-w-52" onClick={(e) => e.stopPropagation()}>
        <span className="font-mono text-xs text-slate-500">{w.ref}</span>{w.is_demo && <Badge tone="blue" className="ml-1.5">demo</Badge>}
        <div className="font-medium text-slate-900 group-hover:text-accent-700">{w.title}</div>
        <div className="text-xs text-slate-500">{titleCase(w.function_key)}</div>
      </Link>) },
    { key: "status", header: "Status", sort: (w) => w.status, render: (w) => <div className="flex flex-wrap items-center gap-1">{w.status === "waiting_human" && w.pending_approvals > 0 ? <Badge tone="amber">Waiting · {w.pending_approvals} pending</Badge> : <><StatusBadge status={w.status} />{w.pending_approvals > 0 && <Badge tone="amber">{w.pending_approvals} pending</Badge>}</>}</div> },
    { key: "progress", header: "Progress", sort: (w) => progressPct(w.progress), render: (w) => <ProgressCell w={w} /> },
    { key: "amount", header: "Amount", align: "right", sort: (w) => w.amount ?? -1, render: (w) => inr(w.amount) },
    { key: "requester", header: "Requester", sort: (w) => w.requester || "", render: (w) => <span className="text-slate-600">{w.requester || "—"}</span> },
    { key: "created_at", header: "Started", sort: (w) => w.created_at, render: (w) => <div className="whitespace-nowrap text-xs text-slate-500">{relTime(w.created_at)}<div className="text-xs text-slate-500">{w.completed_at ? `took ${elapsed(w.started_at || w.created_at, w.completed_at)}` : w.status === "failed" ? "stopped" : "in flight"}</div></div> },
  ];

  return (
    <>
      <PageHeader title="Workflows" subtitle="Every function execution, with its full state, decisions and audit trail." actions={<Button variant="primary" href="/functions/procurement">New request</Button>} />
      <FilterBar>
        <SearchInput className="w-full sm:w-64" value={q} onChange={setQ} placeholder="Search title or WF-1042" label="Search workflows" />
        <Select label="Function" value={fn} onChange={(v) => { setFn(v); setPage(1); }} options={fnOptions} className="!w-auto" />
        <Select label="Date range" value={range} onChange={(v) => { setRange(v); setPage(1); }} options={DATE_RANGES.map((r) => ({ value: r.value, label: r.label }))} className="!w-auto" />
        {anyFilter && <Button size="sm" variant="ghost" onClick={reset}>Clear filters</Button>}
      </FilterBar>
      <Card>
        <div className="overflow-x-auto border-b border-slate-100 p-3">
          <Segmented label="Status" value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={STATUSES.map(([key, label]) => ({ key, label }))} />
        </div>
        <Async state={state} skeletonRows={8}>
          {() => (
            <>
              <DataTable columns={columns} rows={filtered} onRowClick={(w) => { router.push(`/workflows/${w.id}`); }}
                empty={<EmptyState title="No workflows match" hint={anyFilter ? "Try a wider date range or clear the filters." : "Start a new procurement request to see it here."}
                  action={anyFilter ? <Button size="sm" onClick={reset}>Clear filters</Button> : <Button size="sm" variant="primary" href="/functions/procurement">Start procurement</Button>} />} />
              {byDate
                ? <div className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">Showing {filtered.length} of the latest {state.data.items.length} matching workflows in this date range.</div>
                : <Pager page={state.data.page} pages={state.data.pages} total={state.data.total} onPage={setPage} />}
            </>
          )}
        </Async>
      </Card>
    </>
  );
}

export default function Workflows() {
  return <Suspense><List /></Suspense>;
}
