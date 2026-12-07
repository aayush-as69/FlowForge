"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { ExternalLink, FilterX } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { Async, Badge, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Pager, Progress, SearchInput, Segmented, SeverityBadge, Select, Stat, StatusBadge, Tabs } from "@/components/ui";
import { Modal } from "@/components/overlay";
import ExceptionBlock from "@/components/ExceptionBlock";
import { Stepper } from "@/components/inbox-ui";
import { filterExceptions, lifecycle, progressTone, SEVERITY_ORDER, severityOf } from "@/lib/exceptions";
import { relTime, titleCase } from "@/lib/format";

const GROUPS = [["awaiting_review", "Awaiting review"], ["escalated", "Escalated"], ["failed", "Failed"], ["auto_resolved", "Automatically resolved"], ["resolved_by_human", "Resolved by humans"], ["all", "All"]];
const PAGE = 12;
const SEV_OPTIONS = [{ value: "", label: "Any severity" }, ...[...SEVERITY_ORDER].reverse().map((s) => ({ value: s, label: titleCase(s) }))];

export default function Exceptions() {
  const [group, setGroup] = useState("awaiting_review");
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [open, setOpen] = useState(null);
  const summary = useApi("/exceptions/summary", { interval: 6000 });
  // Filtering by severity (derived) and text happens client-side, so fetch the largest page the API allows.
  const state = useApi(`/exceptions?group=${group}&page=1&page_size=100`, { interval: 6000 });
  const counts = summary.data || {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const all = useMemo(() => state.data?.items || [], [state.data]);
  const categories = useMemo(() => [...new Set(all.map((e) => e.category))].sort(), [all]);
  const rows = useMemo(() => filterExceptions(all, { q, severity, category }), [all, q, severity, category]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const current = Math.min(page, pages);
  const pageRows = rows.slice((current - 1) * PAGE, current * PAGE);
  const filtered = Boolean(q || severity || category);
  const clear = () => { setQ(""); setSeverity(""); setCategory(""); setPage(1); };
  const onQ = (v) => { setQ(v); setPage(1); };
  const onSeverity = (v) => { setSeverity(v); setPage(1); };
  const onCategory = (v) => { setCategory(v); setPage(1); };
  const sevCounts = useMemo(() => Object.fromEntries(SEVERITY_ORDER.map((s) => [s, all.filter((e) => severityOf(e) === s).length])), [all]);
  const shown = open && (all.find((e) => e.id === open.id) || open);

  const columns = [
    { key: "severity", header: "Severity", sort: (e) => SEVERITY_ORDER.indexOf(severityOf(e)), render: (e) => <SeverityBadge level={severityOf(e)} /> },
    { key: "code", header: "Exception", sort: (e) => e.code, render: (e) => (
      <div className="min-w-[220px] max-w-[360px]"><div className="font-mono text-xs font-semibold text-slate-800">{e.code}</div><div className="mt-0.5 line-clamp-2 text-sm text-slate-600">{e.message}</div></div>) },
    { key: "workflow", header: "Workflow", sort: (e) => e.workflow_id, render: (e) => (
      <Link href={`/workflows/${e.workflow_id}`} onClick={(ev) => ev.stopPropagation()} className="block min-w-[130px] max-w-[240px] text-accent-600 hover:underline"><span className="font-mono text-xs">{e.workflow_ref}</span><span className="block truncate text-xs text-slate-500">{e.workflow_title}</span></Link>) },
    { key: "category", header: "Category", sort: (e) => e.category, render: (e) => <Badge>{e.category}</Badge> },
    { key: "status", header: "Status", sort: (e) => e.status, render: (e) => <StatusBadge status={e.status} /> },
    { key: "life", header: "Lifecycle", sort: (e) => lifecycle(e).percent, render: (e) => { const l = lifecycle(e); return (
      <div className="w-36"><div className="mb-1 truncate text-xs text-slate-600">{l.outcome.label}</div><Progress value={l.percent} tone={progressTone(e)} label={`Progress of ${e.code}`} /></div>); } },
    { key: "attempts", header: "Tries", align: "right", sort: (e) => e.attempts, render: (e) => e.attempts },
    { key: "detected", header: "Detected", sort: (e) => e.detected_at, render: (e) => <span className="whitespace-nowrap text-xs text-slate-500">{relTime(e.detected_at)}</span> },
  ];

  return (
    <>
      <PageHeader title="Exceptions" subtitle="Exceptions never just stop a workflow: FlowForge classifies them, retries, searches alternatives and only then escalates to a person. Every step is recorded." />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Critical" value={sevCounts.critical} tone={sevCounts.critical ? "red" : "slate"} hint="in this category" />
        <Stat label="High" value={sevCounts.high} tone={sevCounts.high ? "amber" : "slate"} hint="in this category" />
        <Stat label="Needs a person" value={(counts.awaiting_review || 0) + (counts.escalated || 0) + (counts.failed || 0)} tone="blue" hint="awaiting, escalated or failed" />
        <Stat label="Handled automatically" value={counts.auto_resolved || 0} tone="green" hint="no human needed" />
      </div>
      <Tabs value={group} onChange={(g) => { setGroup(g); setPage(1); }} tabs={GROUPS.map(([k, l]) => ({ key: k, label: l, count: k === "all" ? total : counts[k] }))} />
      <div className="mt-4">
        <FilterBar>
          <SearchInput value={q} onChange={onQ} placeholder="Search code, message, workflow" label="Search exceptions" className="w-full sm:w-72" />
          <Select label="Filter by severity" className="!w-auto" value={severity} onChange={onSeverity} options={SEV_OPTIONS} />
          <Select label="Filter by category" className="!w-auto" value={category} onChange={onCategory} options={[{ value: "", label: "Any category" }, ...categories.map((c) => ({ value: c, label: titleCase(c) }))]} />
          {severity === "" && sevCounts.critical > 0 && <Segmented label="Quick filter" value="" onChange={() => onSeverity("critical")} options={[{ key: "", label: "Show only critical", count: sevCounts.critical }]} />}
          {filtered && <Button variant="ghost" size="sm" onClick={clear}><FilterX className="size-3.5" aria-hidden />Clear filters</Button>}
        </FilterBar>
        <Async state={state} skeletonRows={5} empty={Object.assign((d) => !d.items.length, { element: <Card><EmptyState title="No exceptions in this category" hint="That’s good news — or switch category to see how others were handled." /></Card> })}>
          {(d) => (
            <Card>
              <DataTable columns={columns} rows={pageRows} onRowClick={setOpen} initialSort={{ key: "severity", dir: "desc" }}
                empty={<EmptyState title="No exceptions match" hint="Nothing in this category matches the search and filters." action={<Button size="sm" onClick={clear}>Clear filters</Button>} />} />
              <Pager page={current} pages={pages} total={rows.length} onPage={setPage} />
              {d.total > all.length && <p className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">Showing the latest {all.length} of {d.total} exceptions in this category.</p>}
            </Card>
          )}
        </Async>
      </div>
      <Modal open={Boolean(shown)} onClose={() => setOpen(null)} size="lg" title={shown ? `${shown.code}` : ""} description={shown ? `${shown.workflow_ref} · ${shown.workflow_title || ""}` : ""}
        footer={shown && <>
          {["awaiting_review", "escalated"].includes(shown.status) && <Button href="/approvals" variant="primary">Open in Approval center</Button>}
          <Button href={`/workflows/${shown.workflow_id}`}><ExternalLink className="size-3.5" aria-hidden />Open workflow</Button>
        </>}>
        {shown && (
          <div className="space-y-3">
            <Stepper stages={lifecycle(shown).stages} outcomeTone={progressTone(shown)} />
            <ExceptionBlock e={shown} />
            {Object.keys(shown.details || {}).length > 0 && (
              <details className="text-sm"><summary className="cursor-pointer text-xs font-medium text-slate-600">Technical details</summary>
                <pre className="mt-2 max-h-56 overflow-auto rounded-md bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700 ring-1 ring-inset ring-slate-200">{JSON.stringify(shown.details, null, 2)}</pre></details>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
