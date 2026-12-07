"use client";
import { useCallback, useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, CircleX, Clock, FilterX, ShieldCheck, UserRoundX } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { ageLabel, applyFilters, bulkEligible, itemKey, priorityOf } from "@/lib/action-center";
import { Async, Badge, Button, Card, EmptyState, FilterBar, PageHeader, SearchInput, Select, Stat, Tabs, cn } from "@/components/ui";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { CheckBox, PriorityBadge, priorityStyle } from "@/components/inbox-ui";

const TYPE = {
  approval: { label: "Approval", tone: "blue", icon: ShieldCheck, href: () => "/approvals", action: "Review & decide" },
  exception: { label: "Exception", tone: "amber", icon: AlertTriangle, href: (i) => `/workflows/${i.workflow_id}`, action: "Open workflow" },
  failed_workflow: { label: "Failed", tone: "red", icon: CircleX, href: (i) => `/workflows/${i.workflow_id}`, action: "Open workflow" },
};

const BULK = {
  approve: { label: "Approve", variant: "success", past: "approved", confirm: "Approve" },
  reject: { label: "Reject", variant: "danger", past: "rejected", confirm: "Reject", danger: true },
  retry: { label: "Retry", variant: "secondary", past: "queued for retry", confirm: "Retry" },
};

function TaskCard({ item, selected, onSelect, onRetry, busy }) {
  const t = TYPE[item.type];
  const p = priorityOf(item);
  const style = priorityStyle(p);
  const selectable = ["approve", "reject", "retry"].some((a) => bulkEligible(item, a));
  const Icon = t.icon;
  return (
    <li data-priority={p} className={cn("flex flex-wrap items-start gap-3 border-l-4 px-4 py-3.5 transition-colors hover:bg-slate-50/70", style.stripe, style.bg, selected && "bg-accent-50/60")}>
      <div className="flex w-5 shrink-0 justify-center pt-1">
        {selectable ? <CheckBox checked={selected} onChange={(v) => onSelect(item, v)} label={`Select ${item.title}`} /> : <span className="size-4" aria-hidden />}
      </div>
      <div className="min-w-0 flex-1 basis-60">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Badge tone={t.tone}><Icon className="size-3" aria-hidden />{t.label}</Badge>
          <PriorityBadge level={p} />
          <span className="text-sm font-semibold text-slate-900">{item.title}</span>
          <span className="font-mono text-xs text-slate-500">{item.workflow_ref}</span>
        </div>
        <p className="mt-1 text-sm text-slate-600">{item.summary}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
          {item.overdue
            ? <span className="inline-flex items-center gap-1 font-medium text-red-700"><Clock className="size-3.5" aria-hidden />Overdue · {ageLabel(item.age_hours)}</span>
            : <span className="inline-flex items-center gap-1"><Clock className="size-3.5" aria-hidden />waiting {ageLabel(item.age_hours)}</span>}
          {item.escalated && <Badge tone="orange">Escalated</Badge>}
          {item.type === "approval" && <span>Level {item.level} · {item.assigned_role}</span>}
          {item.type === "approval" && item.risk_level && <span>Risk: <b className="font-medium text-slate-700">{item.risk_level}</b></span>}
          {item.type === "exception" && item.code && <span className="font-mono">{item.code}</span>}
          {item.type === "exception" && item.status && <span>{item.status.replace(/_/g, " ")}</span>}
        </div>
        {item.blocked_reason && (
          <p className="mt-1.5 inline-flex items-start gap-1 text-xs text-slate-500"><UserRoundX className="mt-0.5 size-3.5 shrink-0" aria-hidden />You can’t decide this: {item.blocked_reason}</p>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-2 pl-8 sm:pl-0">
        {item.type === "failed_workflow" && item.mine && <Button size="sm" loading={busy} onClick={() => onRetry(item)}>Retry</Button>}
        <Button size="sm" variant={item.type === "approval" && item.mine ? "primary" : "secondary"} href={t.href(item)}>{t.action}<ArrowRight className="size-3.5" aria-hidden /></Button>
      </div>
    </li>
  );
}

const TYPE_OPTIONS = [{ value: "", label: "All types" }, { value: "approval", label: "Approvals" }, { value: "exception", label: "Exceptions" }, { value: "failed_workflow", label: "Failed workflows" }];
const PRIORITY_OPTIONS = [{ value: "", label: "Any priority" }, { value: "urgent", label: "Urgent" }, { value: "high", label: "High" }, { value: "normal", label: "Normal" }, { value: "low", label: "Low" }];
const STATUS_OPTIONS = [{ value: "", label: "Any status" }, { value: "actionable", label: "Actionable by me" }, { value: "blocked", label: "Blocked for me" }, { value: "overdue", label: "Overdue" }];

export default function ActionCenter() {
  const toast = useToast();
  const [tab, setTab] = useState("mine");
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [priority, setPriority] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(null);
  const [selected, setSelected] = useState(() => new Set());
  const [confirm, setConfirm] = useState(null); // bulk action name
  const closeConfirm = useCallback(() => setConfirm(null), []);
  const state = useApi("/action-center", { interval: 8000 });
  const c = state.data?.counts;
  const all = useMemo(() => state.data?.items || [], [state.data]);
  const items = useMemo(() => applyFilters(all, { tab, q, type, priority, status }), [all, tab, q, type, priority, status]);
  const filtered = Boolean(q || type || priority || status);

  // selection is intersected with the visible rows below, so stale keys from a refresh are harmless
  const selectedItems = items.filter((i) => selected.has(itemKey(i)));
  const selectable = items.filter((i) => ["approve", "reject", "retry"].some((a) => bulkEligible(i, a)));
  const allSelected = selectable.length > 0 && selectable.every((i) => selected.has(itemKey(i)));
  const eligibleFor = (a) => selectedItems.filter((i) => bulkEligible(i, a));

  const select = (item, on) => setSelected((s) => { const n = new Set(s); if (on) n.add(itemKey(item)); else n.delete(itemKey(item)); return n; });
  const selectAll = (on) => setSelected((s) => { const n = new Set(s); selectable.forEach((i) => (on ? n.add(itemKey(i)) : n.delete(itemKey(i)))); return n; });
  const clearFilters = () => { setQ(""); setType(""); setPriority(""); setStatus(""); };

  const retry = async (item) => {
    setBusy(item.id);
    try {
      await api(`/workflows/${item.workflow_id}/retry`, { method: "POST" });
      toast.success(`Retry started for ${item.workflow_ref}.`);
      await state.reload();
    } catch (e) { toast.error(`Could not retry ${item.workflow_ref}: ${e.message}`); }
    finally { setBusy(null); }
  };

  // Runs one request per eligible item with the existing endpoints; reports successes and failures together.
  async function runBulk(action) {
    const targets = eligibleFor(action);
    let ok = 0;
    const failed = [];
    for (const it of targets) {
      try {
        if (action === "retry") await api(`/workflows/${it.workflow_id}/retry`, { method: "POST" });
        else await api(`/approvals/${it.id}/decision`, { method: "POST", body: { action, note: `Bulk ${BULK[action].past} from the Action center`, modification: null } });
        ok += 1;
      } catch (e) { failed.push(`${it.workflow_ref}: ${e.message}`); }
    }
    if (ok) toast.success(`${ok} item${ok === 1 ? "" : "s"} ${BULK[action].past}.`);
    if (failed.length) toast.error(`${failed.length} failed. ${failed.slice(0, 2).join(" · ")}`);
    setSelected(new Set());
    await state.reload();
  }

  const urgentCount = all.filter((i) => priorityOf(i) === "urgent").length;
  const confirmTargets = confirm ? eligibleFor(confirm) : [];
  const skipped = confirm ? selectedItems.length - confirmTargets.length : 0;

  return (
    <>
      <PageHeader title="Action center" subtitle="Everything waiting on a person, in one place: approvals, exceptions that need review and failed automations. Urgent and overdue items come first." />
      {state.data && (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Urgent" value={urgentCount} tone={urgentCount ? "red" : "slate"} hint="overdue or escalated" />
          <Stat label="Needs me" value={c?.mine ?? 0} tone="blue" hint="I can act on these" />
          <Stat label="Approvals" value={c?.approvals ?? 0} hint="waiting for a decision" />
          <Stat label="Exceptions and failures" value={(c?.exceptions ?? 0) + (c?.failed ?? 0)} tone={(c?.failed ?? 0) ? "amber" : "slate"} hint={`${c?.failed ?? 0} failed workflow(s)`} />
        </div>
      )}
      <Tabs value={tab} onChange={setTab} tabs={[
        { key: "mine", label: "Needs me", count: c?.mine }, { key: "overdue", label: "Overdue", count: c?.overdue },
        { key: "approvals", label: "Approvals", count: c?.approvals }, { key: "exceptions", label: "Exceptions", count: c?.exceptions },
        { key: "failed", label: "Failed", count: c?.failed }, { key: "all", label: "All" },
      ]} />
      <div className="mt-4">
        <FilterBar>
          <SearchInput value={q} onChange={setQ} placeholder="Search title, summary, workflow, code" label="Search tasks" className="w-full sm:w-72" />
          <Select label="Filter by type" className="!w-auto" value={type} onChange={setType} options={TYPE_OPTIONS} />
          <Select label="Filter by priority" className="!w-auto" value={priority} onChange={setPriority} options={PRIORITY_OPTIONS} />
          <Select label="Filter by status" className="!w-auto" value={status} onChange={setStatus} options={STATUS_OPTIONS} />
          {filtered && <Button variant="ghost" size="sm" onClick={clearFilters}><FilterX className="size-3.5" aria-hidden />Clear filters</Button>}
        </FilterBar>
        <Async state={state} skeletonRows={4}>
          {() => (items.length === 0
            ? <Card><EmptyState title={filtered || all.length ? "No tasks match" : "All clear"}
                hint={filtered ? "Nothing matches the search and filters. Clear them to see everything in this tab." : all.length ? "Nothing in this tab. Try another tab." : "Nothing here needs a person right now."}
                action={filtered ? <Button size="sm" onClick={clearFilters}>Clear filters</Button> : undefined} /></Card>
            : (
              <Card>
                <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-2.5">
                  <CheckBox checked={allSelected} indeterminate={selectedItems.length > 0 && !allSelected} disabled={!selectable.length} onChange={selectAll} label="Select all actionable tasks" />
                  <span className="text-xs text-slate-600" aria-live="polite">
                    {selectedItems.length ? <b className="font-semibold text-slate-900">{selectedItems.length} selected</b> : <>{items.length} task{items.length === 1 ? "" : "s"}{selectable.length ? ` · ${selectable.length} can be handled in bulk` : ""}</>}
                  </span>
                  {selectedItems.length > 0 && (
                    <div className="ml-auto flex flex-wrap items-center gap-2">
                      {["approve", "reject", "retry"].map((a) => {
                        const n = eligibleFor(a).length;
                        return <Button key={a} size="sm" variant={BULK[a].variant} disabled={!n} onClick={() => setConfirm(a)}>{BULK[a].label} ({n})</Button>;
                      })}
                      <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear selection</Button>
                    </div>
                  )}
                </div>
                <ul className="divide-y divide-slate-100">{items.map((i) => <TaskCard key={itemKey(i)} item={i} selected={selected.has(itemKey(i))} onSelect={select} onRetry={retry} busy={busy === i.id} />)}</ul>
              </Card>
            ))}
        </Async>
      </div>
      <ConfirmDialog open={Boolean(confirm)} onClose={closeConfirm} tone={confirm && BULK[confirm].danger ? "danger" : "primary"}
        title={confirm ? `${BULK[confirm].label} ${confirmTargets.length} item${confirmTargets.length === 1 ? "" : "s"}?` : ""}
        confirmLabel={confirm ? `${BULK[confirm].confirm} ${confirmTargets.length}` : "Confirm"}
        message={confirm ? `${confirmTargets.length} selected item${confirmTargets.length === 1 ? "" : "s"} will be ${BULK[confirm].past}. The decision is recorded in the audit trail with a note that it was a bulk action.${skipped ? ` ${skipped} selected item${skipped === 1 ? " is" : "s are"} not eligible and will be skipped (Level 3 decisions need an individual written justification).` : ""}${confirm === "reject" ? " Rejecting cancels the workflow." : ""}` : ""}
        onConfirm={() => runBulk(confirm)} />
    </>
  );
}
