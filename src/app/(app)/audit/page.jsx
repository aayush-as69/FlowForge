"use client";
import { useState } from "react";
import { useApi } from "@/lib/hooks";
import { Download } from "lucide-react";
import { Async, Badge, Button, Card, EmptyState, PageHeader, Pager, SearchInput, Segmented, useToast } from "@/components/ui";
import { csvOf } from "@/lib/format";
import { AuditRow } from "@/components/AuditTimeline";

const ACTORS = [["", "All actors"], ["ai", "AI agents"], ["system", "System"], ["user", "Humans"], ["tool", "Tools"]];

function exportCsv(items) {
  const rows = [["time", "actor_type", "actor", "action", "workflow", "reason"], ...items.map((e) => [e.created_at, e.actor_type, e.actor || "", e.action, e.workflow_ref || "", e.reason || ""])];
  const url = URL.createObjectURL(new Blob([csvOf(rows)], { type: "text/csv;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: "flowforge-audit.csv" });
  document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}

export default function Audit() {
  const toast = useToast();
  const [actor, setActor] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [steps, setSteps] = useState(false);
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page, page_size: 30, include_steps: steps });
  if (actor) params.set("actor_type", actor);
  if (query) params.set("q", query);
  const state = useApi(`/audit?${params}`, { interval: 8000 });
  const chain = useApi("/audit/verify", { interval: 60000 });
  return (
    <>
      <PageHeader title="Audit trail" subtitle="What FlowForge did, why, what it couldn’t do, when it asked a human and what the human decided. Click an event for its input and output."
        actions={chain.data && (chain.data.ok
          ? <Badge tone="green">Hash chain verified · {chain.data.checked} events</Badge>
          : <Badge tone="red">Chain broken · {chain.data.problem_count} problem(s)</Badge>)} />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-3">
          <div className="flex flex-wrap items-center gap-3">
            <Segmented label="Actor" value={actor} onChange={(k) => { setActor(k); setPage(1); }} options={ACTORS.map(([k, l]) => [k, l])} />
            <label className="flex items-center gap-1.5 text-xs text-slate-600"><input type="checkbox" checked={steps} onChange={(e) => { setSteps(e.target.checked); setPage(1); }} />Include step events</label>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <form onSubmit={(e) => { e.preventDefault(); setQuery(q); setPage(1); }} className="flex gap-2"><SearchInput className="w-56" value={q} onChange={setQ} placeholder="Search action, actor, reason" label="Search audit events" /><Button size="sm" type="submit">Search</Button></form>
            <Button size="sm" variant="secondary" disabled={!state.data?.items?.length} onClick={() => { exportCsv(state.data.items); toast(`Exported ${state.data.items.length} events from this page.`, { tone: "success" }); }}><Download className="size-3.5" aria-hidden="true" />Export CSV</Button>
          </div>
        </div>
        <Async state={state} skeletonRows={8} empty={Object.assign((d) => !d.items.length, { element: <EmptyState title="No audit events match" hint="Clear the search or actor filter." /> })}>
          {(d) => (<><ul className="divide-y divide-slate-100">{d.items.map((e) => <AuditRow key={e.id} e={e} showWorkflow showDate />)}</ul><Pager page={d.page} pages={d.pages} total={d.total} onPage={setPage} /></>)}
        </Async>
      </Card>
    </>
  );
}
