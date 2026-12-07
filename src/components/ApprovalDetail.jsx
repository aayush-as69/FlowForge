"use client";
import { useCallback, useState } from "react";
import { Check, ChevronsUp, Pencil, X } from "lucide-react";
import { api } from "@/lib/api";
import { Avatar, Badge, Button, StatusBadge, cn, inputCls } from "@/components/ui";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { VerticalTimeline } from "@/components/inbox-ui";
import { PolicyList, VendorTable } from "@/components/StepViews";
import { amountOf, approvalTimeline, budgetOf, LEVEL_LABEL, needsNote, waitingHours } from "@/lib/approvals";
import { ageLabel } from "@/lib/action-center";
import { fmtDateTime, inr, relTime } from "@/lib/format";

export const RISK_TONE = { low: "green", medium: "amber", high: "red" };
export const LEVEL_TONE = { 2: "amber", 3: "orange" };

function Block({ title, children, tone }) {
  return (
    <div className={cn("rounded-md p-3", tone === "rec" ? "bg-accent-50 ring-1 ring-inset ring-accent-100" : "bg-slate-50")}>
      <div className={cn("mb-1 text-[11px] font-semibold uppercase tracking-wide", tone === "rec" ? "text-accent-700" : "text-slate-500")}>{title}</div>
      <div className="text-sm leading-relaxed text-slate-800">{children}</div>
    </div>
  );
}

function Fact({ label, children, tone }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={cn("tnum mt-0.5 truncate text-sm font-semibold", tone || "text-slate-900")}>{children}</div>
    </div>
  );
}

/**
 * Everything about one approval plus the decision controls. `ask({ title, message, confirmLabel, tone, onConfirm })` lets a parent
 * host the reject confirmation (used when this renders inside a modal); without it the component shows its own ConfirmDialog.
 */
export default function ApprovalDetail({ approval: a, onDone, ask }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [modifying, setModifying] = useState(false);
  const [vendorId, setVendorId] = useState("");
  const [localConfirm, setLocalConfirm] = useState(null);
  const closeLocal = useCallback(() => setLocalConfirm(null), []);
  const sd = a.supporting_data || {};
  const pending = a.status === "pending";
  const vendorOptions = sd.vendor_options || [];
  const amount = amountOf(a);
  const budget = budgetOf(a);
  const blocked = a.can_decide === false;
  const timeline = approvalTimeline(a);
  const hours = waitingHours(a);

  async function act(action, modification) {
    setBusy(action);
    setError(null);
    try {
      await api(`/approvals/${a.id}/decision`, { method: "POST", body: { action, note: note || null, modification: modification || null } });
      const verb = { approve: "approved", reject: "rejected", modify: "modified and approved", escalate: "escalated" }[action];
      toast.success(`${a.workflow_ref} ${verb}.${action === "reject" ? " The workflow was cancelled." : action === "escalate" ? "" : " The workflow resumes automatically."}`);
      onDone?.(action);
    } catch (e) {
      setError(e.message);
      toast.error(e.message);
    } finally {
      setBusy(null);
    }
  }

  function guard(action) {
    if (needsNote(a, action) && !note.trim()) {
      setError("A written justification is required for Level 3 decisions.");
      return false;
    }
    setError(null);
    return true;
  }

  function reject() {
    if (!guard("reject")) return;
    const req = {
      title: `Reject ${a.workflow_ref}?`, confirmLabel: "Reject", tone: "danger",
      message: `Rejecting cancels the workflow “${a.workflow_title || a.title}”. ${note.trim() ? "Your note is recorded in the audit trail." : "No note has been added."} This cannot be undone.`,
      onConfirm: () => act("reject"),
    };
    if (ask) ask(req); else setLocalConfirm(req);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={LEVEL_TONE[a.level] || "amber"}>{LEVEL_LABEL[a.level] || LEVEL_LABEL[2]}</Badge>
        <Badge tone={a.kind === "exception_review" ? "red" : "blue"}>{a.kind === "exception_review" ? "Exception review" : "Approval"}</Badge>
        <Badge>{a.workflow_ref}</Badge>
        <StatusBadge status={a.status} />
        {a.escalated && <Badge tone="orange">Escalated</Badge>}
      </div>

      <div className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-4">
        <div className="min-w-0">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Requester</div>
          <div className="mt-1 flex items-center gap-2"><Avatar name={a.requester || "?"} className="size-6" /><span className="truncate text-sm font-semibold text-slate-900">{a.requester || "—"}</span></div>
        </div>
        <Fact label="Order value">{amount === null ? "—" : inr(amount)}</Fact>
        <Fact label="Budget">{budget === null ? "—" : inr(budget)}</Fact>
        <Fact label={pending ? "Waiting" : "Decided in"}>{ageLabel(hours)} <span className="text-xs font-normal text-slate-500">· {a.assigned_role}</span></Fact>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_260px]">
        <div className="min-w-0 space-y-3">
          <div className="grid gap-3 md:grid-cols-2">
            <Block title="What happened">{a.summary}</Block>
            <Block title="Why a human is needed">{a.reason}</Block>
            <Block title="FlowForge recommendation" tone="rec">{a.recommendation}</Block>
            <Block title="Risk"><Badge tone={RISK_TONE[a.risk_level]} className="mr-1.5">{a.risk_level}</Badge>{a.risk}</Block>
          </div>
          {sd.ai_rationale && <div className="rounded-md border border-dashed border-slate-300 p-3 text-xs text-slate-600"><span className="font-semibold">AI rationale:</span> {sd.ai_rationale}</div>}
          {sd.price && (
            <div className="flex flex-wrap gap-6 rounded-md px-3 py-2 text-sm ring-1 ring-inset ring-slate-200">
              <Fact label="Quoted unit price">{inr(sd.price.unit)}</Fact>
              <Fact label="Historical average">{inr(sd.price.historical)}</Fact>
              <Fact label="Deviation" tone="text-amber-700">+{sd.price.delta_pct}%</Fact>
              <Fact label="Budget">{inr(sd.budget)}</Fact>
            </div>
          )}
          {sd.alternatives_rejected?.length > 0 && (
            <div>
              <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Alternatives FlowForge checked</div>
              <ul className="space-y-1">{sd.alternatives_rejected.map((r) => <li key={r.vendor} className="text-xs text-slate-700"><span className="mr-1 text-red-500">✕</span><span className="font-medium">{r.vendor}</span> — {r.why.join("; ")}</li>)}</ul>
            </div>
          )}
          {sd.offers && <VendorTable offers={sd.offers} selectedId={sd.selected?.vendor_id} compact />}
          {sd.policy?.results && <details className="text-sm"><summary className="cursor-pointer text-xs font-medium text-slate-600">Policy results</summary><div className="mt-2"><PolicyList results={sd.policy.results} /></div></details>}
          {Array.isArray(sd.policy) && <PolicyList results={sd.policy} />}
        </div>
        <aside className="rounded-lg border border-slate-200 p-3" aria-label="Approval timeline">
          <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Timeline</h3>
          <VerticalTimeline items={timeline} />
          <p className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-500">Requested {relTime(a.created_at)} · {fmtDateTime(a.created_at)}</p>
        </aside>
      </div>

      {!pending ? (
        <div className="rounded-md bg-slate-50 p-3 text-sm"><span className="font-medium">{a.decided_by}</span> ({a.decided_by_role}) <StatusBadge status={a.status} /> · {fmtDateTime(a.decided_at)}{a.decision_note && <p className="mt-1 text-slate-600">“{a.decision_note}”</p>}</div>
      ) : (
        <div className="sticky bottom-0 -mx-1 space-y-2 border-t border-slate-200 bg-white/95 px-1 pb-1 pt-3 backdrop-blur">
          {blocked && <div className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900">{a.cannot_decide_reason}</div>}
          <textarea className={cn(inputCls, "h-16 py-2")} aria-label="Decision note" placeholder={a.level === 3 ? "Written justification (required for Level 3 decisions)" : "Note (optional) — recorded in the audit trail"} value={note} onChange={(e) => setNote(e.target.value)} />
          {modifying && (
            <div className="flex flex-wrap items-center gap-2 rounded-md bg-slate-50 p-2">
              <select className={cn(inputCls, "w-full sm:w-64")} value={vendorId} onChange={(e) => setVendorId(e.target.value)} aria-label="Choose vendor">
                <option value="">Choose a different vendor…</option>
                {vendorOptions.map((o) => <option key={o.vendor_id} value={o.vendor_id}>{o.name} — {inr(o.total)} · {o.delivery_days}d</option>)}
              </select>
              <Button variant="primary" size="sm" disabled={!vendorId} loading={busy === "modify"} onClick={() => { if (guard("modify")) act("modify", { vendor_id: Number(vendorId) }); }}>Apply modification</Button>
              <Button size="sm" variant="ghost" onClick={() => setModifying(false)}>Cancel</Button>
            </div>
          )}
          {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
          <div className="flex flex-wrap gap-2">
            {a.options.includes("approve") && <Button variant="success" size="lg" className="min-w-32 flex-1 sm:flex-none" disabled={blocked || Boolean(busy)} loading={busy === "approve"} onClick={() => { if (guard("approve")) act("approve"); }}><Check className="size-4" aria-hidden />Approve</Button>}
            {a.options.includes("reject") && <Button variant="danger" size="lg" className="min-w-32 flex-1 sm:flex-none" disabled={blocked || Boolean(busy)} loading={busy === "reject"} onClick={reject}><X className="size-4" aria-hidden />Reject</Button>}
            {a.options.includes("modify") && <Button size="lg" disabled={blocked || !vendorOptions.length || Boolean(busy)} onClick={() => setModifying(true)}><Pencil className="size-4" aria-hidden />Modify</Button>}
            {a.options.includes("escalate") && <Button variant="ghost" size="lg" disabled={blocked || Boolean(busy)} loading={busy === "escalate"} onClick={() => act("escalate")}><ChevronsUp className="size-4" aria-hidden />Escalate</Button>}
          </div>
        </div>
      )}
      {localConfirm && (
        <ConfirmDialog open onClose={closeLocal} title={localConfirm.title} message={localConfirm.message}
          confirmLabel={localConfirm.confirmLabel} tone={localConfirm.tone} onConfirm={localConfirm.onConfirm} />
      )}
    </div>
  );
}
