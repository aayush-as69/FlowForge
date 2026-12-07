"use client";
import { useCallback, useMemo, useRef, useState } from "react";
import { FilterX } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { Async, Avatar, Badge, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Pager, SearchInput, Select, Stat, StatusBadge, Tabs } from "@/components/ui";
import { ConfirmDialog, Modal } from "@/components/overlay";
import ApprovalDetail, { LEVEL_TONE, RISK_TONE } from "@/components/ApprovalDetail";
import { amountOf, filterApprovals, LEVEL_LABEL, waitingHours } from "@/lib/approvals";
import { ageLabel } from "@/lib/action-center";
import { inr, relTime } from "@/lib/format";

const LEVEL_OPTIONS = [{ value: "", label: "Any level" }, { value: "2", label: "Level 2 · Review" }, { value: "3", label: "Level 3 · Human decision" }];
const RISK_OPTIONS = [{ value: "", label: "Any risk" }, { value: "high", label: "High risk" }, { value: "medium", label: "Medium risk" }, { value: "low", label: "Low risk" }];
const KIND_OPTIONS = [{ value: "", label: "All kinds" }, { value: "approval", label: "Approvals" }, { value: "exception_review", label: "Exception reviews" }];

export default function Approvals() {
  const [tab, setTab] = useState("pending");
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [level, setLevel] = useState("");
  const [risk, setRisk] = useState("");
  const [kind, setKind] = useState("");
  const [open, setOpen] = useState(null); // the approval shown in the detail panel
  const [confirm, setConfirm] = useState(null);
  const confirmOpen = useRef(false);
  // stable callbacks: the Modal re-focuses whenever its onClose identity changes
  const closeDetail = useCallback(() => { if (!confirmOpen.current) setOpen(null); }, []);
  const closeConfirm = useCallback(() => { confirmOpen.current = false; setConfirm(null); }, []);
  const state = useApi(`/approvals?status=${tab}&page=${page}&page_size=20`, { interval: 5000 });
  const filtered = Boolean(q || level || risk || kind);
  const clear = () => { setQ(""); setLevel(""); setRisk(""); setKind(""); };

  const rows = useMemo(() => filterApprovals(state.data?.items || [], { q, level, risk, kind }), [state.data, q, level, risk, kind]);
  const live = open && (state.data?.items || []).find((a) => a.id === open.id);
  const shown = live || open; // newest data when the list still has it, else the snapshot we opened

  const columns = [
    { key: "title", header: "Request", sort: (a) => a.title, render: (a) => (
      <div className="min-w-[220px] max-w-[380px]">
        <div className="truncate text-sm font-medium text-slate-900">{a.title}</div>
        <div className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500"><span className="font-mono">{a.workflow_ref}</span>{a.escalated && <Badge tone="orange">Escalated</Badge>}{a.kind === "exception_review" && <Badge tone="red">Exception</Badge>}</div>
      </div>) },
    { key: "requester", header: "Requester", sort: (a) => a.requester || "", render: (a) => (
      <div className="flex items-center gap-2"><Avatar name={a.requester || "?"} className="size-6" /><span className="whitespace-nowrap text-sm text-slate-700">{a.requester || "—"}</span></div>) },
    { key: "amount", header: "Amount", align: "right", sort: (a) => amountOf(a) ?? -1, render: (a) => { const v = amountOf(a); return <span className="whitespace-nowrap font-medium text-slate-900">{v === null ? "—" : inr(v)}</span>; } },
    { key: "level", header: "Level", sort: (a) => a.level, render: (a) => <Badge tone={LEVEL_TONE[a.level] || "amber"} className="whitespace-nowrap">{a.level === 3 ? "Level 3" : "Level 2"}</Badge> },
    { key: "risk", header: "Risk", sort: (a) => ["low", "medium", "high"].indexOf(a.risk_level), render: (a) => <Badge tone={RISK_TONE[a.risk_level]}>{a.risk_level}</Badge> },
    { key: "status", header: "Status", sort: (a) => a.status, render: (a) => <StatusBadge status={a.status === "pending" ? "awaiting_review" : a.status} /> },
    { key: "assigned", header: "Assigned to", sort: (a) => a.assigned_role, render: (a) => <span className="text-sm capitalize text-slate-700">{a.assigned_role}</span> },
    { key: "age", header: tab === "pending" ? "Waiting" : "Requested", sort: (a) => waitingHours(a), render: (a) => <span className="whitespace-nowrap text-xs text-slate-500" title={a.created_at}>{tab === "pending" ? ageLabel(waitingHours(a)) : relTime(a.created_at)}</span> },
    { key: "act", header: "Action", render: (a) => <Button size="sm" variant={a.status === "pending" && a.can_decide !== false ? "primary" : "secondary"} onClick={(e) => { e.stopPropagation(); setOpen(a); }}>{a.status === "pending" ? "Review" : "View"}</Button> },
  ];

  return (
    <>
      <PageHeader title="Approval center" subtitle="Human decisions FlowForge is waiting for. Each shows what happened, why, the relevant data and FlowForge’s recommendation. After you decide, the workflow resumes automatically." />
      {state.data && tab === "pending" && (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Waiting for a decision" value={state.data.pending_total ?? 0} tone="blue" />
          <Stat label="Level 3 on this page" value={state.data.items.filter((a) => a.level === 3).length} tone="amber" hint="needs written justification" />
          <Stat label="High risk on this page" value={state.data.items.filter((a) => a.risk_level === "high").length} tone="red" />
          <Stat label="Pending value on this page" value={inr(state.data.items.reduce((s, a) => s + (amountOf(a) || 0), 0))} />
        </div>
      )}
      <Tabs value={tab} onChange={(t) => { setTab(t); setPage(1); }} tabs={[{ key: "pending", label: "Needs a decision", count: state.data?.pending_total }, { key: "decided", label: "Decided" }]} />
      <div className="mt-4">
        <FilterBar>
          <SearchInput value={q} onChange={setQ} placeholder="Search request, requester, workflow" label="Search approvals" className="w-full sm:w-72" />
          <Select label="Filter by level" className="!w-auto" value={level} onChange={setLevel} options={LEVEL_OPTIONS} />
          <Select label="Filter by risk" className="!w-auto" value={risk} onChange={setRisk} options={RISK_OPTIONS} />
          <Select label="Filter by kind" className="!w-auto" value={kind} onChange={setKind} options={KIND_OPTIONS} />
          {filtered && <Button variant="ghost" size="sm" onClick={clear}><FilterX className="size-3.5" aria-hidden />Clear filters</Button>}
        </FilterBar>
        <Async state={state} skeletonRows={5} empty={Object.assign((d) => !d.items.length, { element: <Card><EmptyState title={tab === "pending" ? "Nothing waiting on a human" : "No decisions recorded yet"} hint={tab === "pending" ? "FlowForge is handling everything on its own. Run a procurement demo to see an approval appear." : "Decided approvals appear here with who decided and why."} /></Card> })}>
          {(d) => (
            <Card>
              <DataTable columns={columns} rows={rows} onRowClick={setOpen}
                empty={<EmptyState title="No approvals match" hint="Nothing on this page matches the search and filters." action={<Button size="sm" onClick={clear}>Clear filters</Button>} />} />
              <Pager page={d.page} pages={d.pages} total={d.total} onPage={setPage} />
            </Card>
          )}
        </Async>
      </div>

      <Modal open={Boolean(shown)} size="xl" title={shown?.title || ""} description={shown ? `${shown.workflow_ref} · ${shown.workflow_title || ""}` : ""}
        onClose={closeDetail}>
        {shown && (
          <ApprovalDetail approval={shown} onDone={() => { setOpen(null); state.reload(); }}
            ask={(req) => { confirmOpen.current = true; setConfirm(req); }} />
        )}
      </Modal>
      {confirm && (
        <ConfirmDialog open title={confirm.title} message={confirm.message} confirmLabel={confirm.confirmLabel} tone={confirm.tone}
          onClose={closeConfirm} onConfirm={confirm.onConfirm} />
      )}
    </>
  );
}
