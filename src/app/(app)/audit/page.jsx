"use client";
import { useMemo, useRef, useState } from "react";
import { Download, FilterX } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Async, Badge, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Pager, SearchInput, Segmented, Select, cn, inputCls } from "@/components/ui";
import { useToast } from "@/components/overlay";
import AuditTimeline, { AuditRow, humanAction } from "@/components/AuditTimeline";
import { CATEGORIES, categoryLabel, categoryOf, dayKey, downloadText, filterEvents, groupByDay, hasClientFilters, toCsv, toJson } from "@/lib/audit-events";
import { fmtDate, fmtDateTime, titleCase } from "@/lib/format";

const ACTORS = [{ value: "", label: "All actors" }, { value: "ai", label: "AI agents" }, { value: "system", label: "System" }, { value: "user", label: "Humans" }, { value: "tool", label: "Tools" }];
const CAT_OPTIONS = [{ value: "", label: "All categories" }, ...CATEGORIES.map((c) => ({ value: c.key, label: c.label }))];
const PAGE = 30;
const MAX_EXPORT_PAGES = 10; // 1000 events

export default function Audit() {
  const toast = useToast();
  const [actor, setActor] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState(""); // debounced text sent to the API
  const [steps, setSteps] = useState(false);
  const [view, setView] = useState("timeline");
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState("");
  const timer = useRef(null);

  const client = hasClientFilters({ category, status, from, to });
  const base = new URLSearchParams({ include_steps: steps });
  if (actor) base.set("actor_type", actor);
  if (query) base.set("q", query);
  // category, status and dates are not API filters: load the largest page and filter here, paging locally.
  const params = new URLSearchParams(base);
  params.set("page", client ? 1 : page);
  params.set("page_size", client ? 100 : PAGE);
  const state = useApi(`/audit?${params}`, { interval: 8000 });
  const chain = useApi("/audit/verify", { interval: 60000 });

  const loaded = useMemo(() => state.data?.items || [], [state.data]);
  const statuses = useMemo(() => [...new Set(loaded.map((e) => e.status).filter(Boolean))].sort(), [loaded]);
  const rows = useMemo(() => (client ? filterEvents(loaded, { category, status, from, to }) : loaded), [client, loaded, category, status, from, to]);
  const pages = client ? Math.max(1, Math.ceil(rows.length / PAGE)) : state.data?.pages || 1;
  const current = client ? Math.min(page, pages) : page;
  const pageRows = client ? rows.slice((current - 1) * PAGE, current * PAGE) : rows;
  const total = client ? rows.length : state.data?.total || 0;
  const filtered = Boolean(actor || category || status || from || to || q || steps);

  const reset = (fn) => (v) => { fn(v); setPage(1); };
  const onQ = (v) => { setQ(v); clearTimeout(timer.current); timer.current = setTimeout(() => { setQuery(v.trim()); setPage(1); }, 300); };
  const clear = () => { clearTimeout(timer.current); setActor(""); setCategory(""); setStatus(""); setFrom(""); setTo(""); setQ(""); setQuery(""); setSteps(false); setPage(1); };

  // Export fetches every event matching the API filters (up to 1000), applies the client-side filters, then downloads.
  async function exportAs(kind) {
    setExporting(kind);
    try {
      let all = [];
      for (let p = 1; p <= MAX_EXPORT_PAGES; p++) {
        const qs = new URLSearchParams(base);
        qs.set("page", p); qs.set("page_size", 100);
        const d = await api(`/audit?${qs}`);
        all = all.concat(d.items);
        if (p >= d.pages) break;
      }
      const out = filterEvents(all, { category, status, from, to });
      if (!out.length) { toast.error("Nothing to export with the current filters."); return; }
      const stamp = new Date().toISOString().slice(0, 10);
      const ok = kind === "csv"
        ? downloadText(`flowforge-audit-${stamp}.csv`, toCsv(out), "text/csv")
        : downloadText(`flowforge-audit-${stamp}.json`, toJson(out), "application/json");
      if (ok) toast.success(`Exported ${out.length} event${out.length === 1 ? "" : "s"} as ${kind.toUpperCase()}.`);
      else toast.error("Downloads are not available in this browser.");
    } catch (e) { toast.error(`Export failed: ${e.message}`); }
    finally { setExporting(""); }
  }

  const columns = [
    { key: "ts", header: "Time", sort: (e) => e.ts, render: (e) => <span className="tnum whitespace-nowrap font-mono text-xs text-slate-500">{fmtDateTime(e.ts)}</span> },
    { key: "action", header: "Event", sort: (e) => e.action, render: (e) => <div className="min-w-[200px] max-w-[360px]"><div className="text-sm font-medium text-slate-900">{humanAction(e.action)}</div>{e.reason && <div className="line-clamp-2 text-xs text-slate-500">{e.reason}</div>}</div> },
    { key: "cat", header: "Category", sort: (e) => categoryOf(e.action), render: (e) => <Badge>{categoryLabel(categoryOf(e.action))}</Badge> },
    { key: "actor", header: "Actor", sort: (e) => e.actor || "", render: (e) => <div className="whitespace-nowrap text-sm text-slate-700">{e.actor}<span className="ml-1.5 text-xs text-slate-400">{titleCase(e.actor_type)}</span></div> },
    { key: "wf", header: "Workflow", sort: (e) => e.workflow_ref || "", render: (e) => e.workflow_ref ? <span className="font-mono text-xs text-slate-600">{e.workflow_ref}</span> : <span className="text-slate-300">—</span> },
    { key: "result", header: "Result", sort: (e) => e.result || "", render: (e) => e.result && e.result !== "recorded" ? <Badge tone={{ ok: "green", pass: "green", approved: "green", exception: "amber", failed: "red", error: "red", blocked: "red", denied: "red" }[e.result] || "slate"}>{e.result}</Badge> : <span className="text-slate-300">—</span> },
    { key: "status", header: "Status", sort: (e) => e.status || "", render: (e) => <span className="text-xs text-slate-600">{e.status || "—"}</span> },
  ];
  const [openId, setOpenId] = useState(null);
  const openRow = pageRows.find((e) => e.id === openId);

  return (
    <>
      <PageHeader title="Audit trail" subtitle="What FlowForge did, why, what it couldn’t do, when it asked a human and what the human decided. Click an event for its input and output."
        actions={<>
          {chain.data && (chain.data.ok
            ? <Badge tone="green">Hash chain verified · {chain.data.checked} events</Badge>
            : <Badge tone="red">Chain broken · {chain.data.problem_count} problem(s)</Badge>)}
          <Button size="sm" loading={exporting === "csv"} disabled={Boolean(exporting)} onClick={() => exportAs("csv")}><Download className="size-3.5" aria-hidden />Export CSV</Button>
          <Button size="sm" loading={exporting === "json"} disabled={Boolean(exporting)} onClick={() => exportAs("json")}><Download className="size-3.5" aria-hidden />Export JSON</Button>
        </>} />
      <FilterBar>
        <SearchInput value={q} onChange={onQ} placeholder="Search action, actor, reason" label="Search audit events" className="w-full sm:w-64" />
        <Select label="Filter by actor type" className="!w-auto" value={actor} onChange={reset(setActor)} options={ACTORS} />
        <Select label="Filter by category" className="!w-auto" value={category} onChange={reset(setCategory)} options={CAT_OPTIONS} />
        <Select label="Filter by status" className="!w-auto" value={status} onChange={reset(setStatus)} options={[{ value: "", label: "Any status" }, ...statuses.map((s) => ({ value: s, label: titleCase(s) }))]} />
        <label className="flex items-center gap-1.5 text-xs text-slate-600">From<input type="date" aria-label="From date" value={from} max={to || undefined} onChange={(e) => reset(setFrom)(e.target.value)} className={cn(inputCls, "w-auto")} /></label>
        <label className="flex items-center gap-1.5 text-xs text-slate-600">To<input type="date" aria-label="To date" value={to} min={from || undefined} onChange={(e) => reset(setTo)(e.target.value)} className={cn(inputCls, "w-auto")} /></label>
        <label className="flex items-center gap-1.5 text-xs text-slate-600"><input type="checkbox" checked={steps} onChange={(e) => reset(setSteps)(e.target.checked)} className="accent-accent-600" />Include step events</label>
        {filtered && <Button variant="ghost" size="sm" onClick={clear}><FilterX className="size-3.5" aria-hidden />Clear filters</Button>}
        <div className="ml-auto"><Segmented label="View" value={view} onChange={setView} options={[{ key: "timeline", label: "Timeline" }, { key: "table", label: "Table" }]} /></div>
      </FilterBar>
      <Async state={state} skeletonRows={8} empty={Object.assign((d) => !d.items.length, { element: <Card><EmptyState title="No audit events match" hint="Clear the search or filters." action={filtered ? <Button size="sm" onClick={clear}>Clear filters</Button> : undefined} /></Card> })}>
        {() => (
          <Card>
            {client && <p className="border-b border-slate-100 bg-slate-50/60 px-4 py-2 text-xs text-slate-500">Category, status and date filters apply to the latest {loaded.length} events matching the other filters{state.data.total > loaded.length ? ` (of ${state.data.total})` : ""}. Export covers up to {MAX_EXPORT_PAGES * 100}.</p>}
            {pageRows.length === 0 ? <EmptyState title="No audit events match" hint="Nothing matches the category, status or date filters." action={<Button size="sm" onClick={clear}>Clear filters</Button>} />
              : view === "table" ? (
                <>
                  <DataTable columns={columns} rows={pageRows} onRowClick={(e) => setOpenId(e.id === openId ? null : e.id)} initialSort={{ key: "ts", dir: "desc" }} />
                  {openRow && <ul className="border-t border-slate-100 bg-slate-50/50"><AuditRow e={openRow} showWorkflow showDate /></ul>}
                </>
              ) : (
                groupByDay(pageRows).map((g) => (
                  <section key={g.day} aria-label={g.day}>
                    <h3 className="sticky top-0 z-[1] border-b border-slate-100 bg-slate-50 px-4 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{g.day === "unknown" ? "Unknown date" : fmtDate(g.events[0].ts)}{g.day === dayKey(new Date()) && " · Today"}</h3>
                    <AuditTimeline events={g.events} showWorkflow />
                  </section>
                ))
              )}
            <Pager page={current} pages={pages} total={total} onPage={setPage} />
          </Card>
        )}
      </Async>
    </>
  );
}
