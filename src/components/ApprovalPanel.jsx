"use client";
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { Avatar, Badge, StatusBadge, cn } from "@/components/ui";
import ApprovalDetail, { LEVEL_TONE } from "@/components/ApprovalDetail";
import { LEVEL_LABEL } from "@/lib/approvals";
import { relTime } from "@/lib/format";

/** Collapsible approval card (used on the workflow page). The full detail and decision controls live in ApprovalDetail. */
export default function ApprovalPanel({ approval: a, onDone, defaultOpen = true }) {
  const [open, setOpen] = useState(defaultOpen);
  const pending = a.status === "pending";
  return (
    <div className="rounded-lg border border-slate-200 bg-surface shadow-[0_1px_2px_rgba(15,23,42,.04)]">
      <button className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <div className="flex min-w-0 items-start gap-3">
          <Avatar name={a.requester || "?"} className="mt-0.5 size-8" />
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <Badge tone={LEVEL_TONE[a.level] || "amber"}>{LEVEL_LABEL[a.level] || LEVEL_LABEL[2]}</Badge>
              <Badge tone={a.kind === "exception_review" ? "red" : "blue"}>{a.kind === "exception_review" ? "Exception review" : "Approval"}</Badge>
              <Badge>{a.workflow_ref}</Badge>
              {a.escalated && <Badge tone="orange">Escalated</Badge>}
              {!pending && <StatusBadge status={a.status} />}
            </div>
            <div className="text-sm font-semibold text-slate-900">{a.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">Requested by {a.requester || "—"} · assigned to <span className="font-medium">{a.assigned_role}</span> · {relTime(a.created_at)}</div>
          </div>
        </div>
        <ChevronDown aria-hidden className={cn("mt-1 size-4 shrink-0 text-slate-400 transition-transform", open && "rotate-180")} />
      </button>
      {open && <div className="border-t border-slate-100 p-4"><ApprovalDetail approval={a} onDone={onDone} /></div>}
    </div>
  );
}
