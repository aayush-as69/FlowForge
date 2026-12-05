"use client";
import { CircleCheckBig, Inbox, OctagonX, TriangleAlert } from "lucide-react";
import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { ageLabel, filterItems } from "@/lib/action-center";
import { Async, Badge, Button, Card, EmptyState, PageHeader, SEVERITY_BAR, SearchInput, Stat, Tabs, cn, useToast } from "@/components/ui";

const TYPE = {
  approval: { label: "Approval", tone: "blue", href: () => "/approvals", action: "Review & decide" },
  exception: { label: "Exception", tone: "amber", href: (i) => `/workflows/${i.workflow_id}`, action: "Open workflow" },
  failed_workflow: { label: "Failed", tone: "red", href: (i) => `/workflows/${i.workflow_id}`, action: "Open workflow" },
};

/** How urgent an item looks: overdue or failed first, then escalated, then everything else. */
const priorityOf = (i) => (i.overdue || i.type === "failed_workflow" ? "high" : i.escalated ? "medium" : "info");
const PRIORITY_LABEL = { high: "Urgent", medium: "Escalated", info: "Normal" };
const retriable = (i) => i.type === "failed_workflow" && i.mine;

function Row({ item, onRetry, busy, selected, onToggle }) {
  const t = TYPE[item.type];
  const priority = priorityOf(item);
  return (
    <li className={cn("flex flex-wrap items-start gap-3 px-4 py-3.5 transition-colors hover:bg-slate-50/70", SEVERITY_BAR[priority], priority === "high" && "bg-red-50/30")}>
      {retriable(item) && <input type="checkbox" className="mt-1 size-4 rounded border-slate-300 accent-accent-600" checked={selected} onChange={() => onToggle(item)} aria-label={`Select ${item.title}`} />}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={t.tone}>{t.label}</Badge>
          <span className="text-sm font-medium text-slate-900">{item.title}</span>
          <span className="text-xs text-slate-500">{item.workflow_ref}</span>
          {item.overdue && <Badge tone="red">Overdue · {ageLabel(item.age_hours)}</Badge>}
          {!item.overdue && <span className="text-xs text-slate-500">waiting {ageLabel(item.age_hours)}</span>}
          {item.escalated && <Badge tone="amber">Escalated</Badge>}
        </div>
        <p className="mt-1 text-sm text-slate-600">{item.summary}</p>
        {item.blocked_reason && <p className="mt-1 text-xs text-slate-500">You can’t decide this: {item.blocked_reason}</p>}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <span className="hidden text-[11px] font-medium uppercase tracking-wide text-slate-400 sm:inline">{PRIORITY_LABEL[priority]}</span>
        {item.type === "failed_workflow" && item.mine && <Button size="sm" loading={busy} onClick={() => onRetry(item)}>Retry</Button>}
        <Link href={t.href(item)} className="inline-flex h-8 items-center rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-700 transition-colors hover:bg-slate-50">{t.action}</Link>
      </div>
    </li>
  );
}

export default function ActionCenter() {
  const toast = useToast();
  const [tab, setTab] = useState("mine");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(null);
  const [bulk, setBulk] = useState(false);
  const [selected, setSelected] = useState([]);
  const [error, setError] = useState(null);
  const state = useApi("/action-center", { interval: 8000 });

  const retry = async (item) => {
    setBusy(item.id); setError(null);
    try { await api(`/workflows/${item.workflow_id}/retry`, { method: "POST" }); await state.reload(); toast(`${item.workflow_ref} was retried.`, { tone: "success" }); }
    catch (e) { setError(e.message); }
    finally { setBusy(null); }
  };
  const retrySelected = async (items) => {
    setBulk(true); setError(null);
    let ok = 0;
    for (const item of items) {
      try { await api(`/workflows/${item.workflow_id}/retry`, { method: "POST" }); ok += 1; } catch (e) { setError(`${item.workflow_ref}: ${e.message}`); }
    }
    setSelected([]); setBulk(false); await state.reload();
    if (ok) toast(`${ok} workflow${ok === 1 ? "" : "s"} retried.`, { tone: "success" });
  };
  const toggle = (item) => setSelected((s) => (s.includes(item.id) ? s.filter((x) => x !== item.id) : [...s, item.id]));

  const c = state.data?.counts;
  return (
    <>
      <PageHeader title="Action center" subtitle="Everything waiting on a person, in one place: approvals, exceptions that need review and failed automations. Overdue items come first." />
      {c && (
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat icon={Inbox} label="Needs me" value={c.mine} tone={c.mine ? "blue" : "slate"} />
          <Stat icon={TriangleAlert} label="Overdue items" value={c.overdue} tone={c.overdue ? "red" : "slate"} />
          <Stat icon={CircleCheckBig} label="Approvals" value={c.approvals} tone={c.approvals ? "amber" : "slate"} />
          <Stat icon={OctagonX} label="Failed" value={c.failed} tone={c.failed ? "red" : "slate"} />
        </div>
      )}
      <Tabs value={tab} onChange={(t) => { setTab(t); setSelected([]); }} tabs={[
        { key: "mine", label: "Needs me", count: c?.mine }, { key: "overdue", label: "Overdue", count: c?.overdue },
        { key: "approvals", label: "Approvals", count: c?.approvals }, { key: "exceptions", label: "Exceptions", count: c?.exceptions },
        { key: "failed", label: "Failed", count: c?.failed }, { key: "all", label: "All" },
      ]} />
      <div className="mt-3 max-w-sm"><SearchInput value={q} onChange={setQ} placeholder="Search title, summary or WF-1042" label="Search action items" /></div>
      {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
      <div className="mt-4">
        <Async state={state} skeletonRows={4}>
          {(d) => {
            const needle = q.trim().toLowerCase();
            const items = filterItems(d.items, tab).filter((i) => !needle || [i.title, i.summary, i.workflow_ref].some((x) => String(x || "").toLowerCase().includes(needle)));
            const picked = items.filter((i) => retriable(i) && selected.includes(i.id));
            const canBulk = items.some(retriable);
            return items.length === 0
              ? <Card><EmptyState icon={<Inbox className="size-4" />} title="All clear" hint={needle ? "No item matches your search." : "Nothing here needs a person right now."} /></Card>
              : (
                <Card>
                  {canBulk && (
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-2 text-xs text-slate-600">
                      <label className="flex items-center gap-2"><input type="checkbox" className="size-4 rounded border-slate-300 accent-accent-600" checked={picked.length > 0 && picked.length === items.filter(retriable).length}
                        onChange={(e) => setSelected(e.target.checked ? items.filter(retriable).map((i) => i.id) : [])} />Select all failed</label>
                      <Button size="sm" variant="primary" loading={bulk} disabled={!picked.length} onClick={() => retrySelected(picked)}>Retry {picked.length || ""} selected</Button>
                    </div>
                  )}
                  <ul className="divide-y divide-slate-100">{items.map((i) => <Row key={`${i.type}-${i.id}`} item={i} onRetry={retry} busy={busy === i.id} selected={selected.includes(i.id)} onToggle={toggle} />)}</ul>
                </Card>
              );
          }}
        </Async>
      </div>
    </>
  );
}
