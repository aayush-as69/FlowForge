"use client";
import { Badge, Progress, SeverityBadge, StatusBadge, cn } from "@/components/ui";
import { Stepper } from "@/components/inbox-ui";
import { lifecycle, progressTone, severityOf } from "@/lib/exceptions";
import { fmtDateTime } from "@/lib/format";

/** One exception with its severity, lifecycle (detected, retry, outcome) and the recorded resolution trace. */
export default function ExceptionBlock({ e }) {
  const life = lifecycle(e);
  const sev = severityOf(e);
  return (
    <div className={cn("rounded-md border p-3", sev === "critical" ? "border-red-200 bg-red-50/30" : "border-slate-200")}>
      <div className="flex flex-wrap items-center gap-1.5">
        <SeverityBadge level={sev} />
        <span className="font-mono text-xs font-semibold text-slate-800">{e.code}</span>
        <StatusBadge status={e.status} />
        <Badge>{e.category}</Badge>
        <Badge tone={e.recoverable ? "green" : "red"}>{e.recoverable ? "recoverable" : "not recoverable"}</Badge>
        <span className="text-[11px] text-slate-500">{e.attempts} attempt(s) · detected {fmtDateTime(e.detected_at)}</span>
      </div>
      <p className="mt-1.5 text-sm text-slate-800">{e.message}</p>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <Stepper stages={life.stages} outcomeTone={progressTone(e)} />
        <div className="w-24"><Progress value={life.percent} tone={progressTone(e)} label="Exception progress" /></div>
      </div>
      {e.resolution && <p className="mt-2 text-sm text-slate-600"><b>Resolution:</b> {e.resolution}{e.resolved_by && <span className="text-xs"> — {e.resolved_by}</span>}</p>}
      {e.resolution_trace?.length > 0 && (
        <ol className="mt-2 space-y-1 border-l-2 border-slate-200 pl-3">
          {e.resolution_trace.map((t, i) => <li key={i} className="text-xs text-slate-600"><span className={t.ok ? "text-emerald-600" : "text-red-600"}>{t.ok ? "✓" : "✕"}</span> <span className="font-mono text-[11px] text-slate-500">{t.action}</span> — {t.message}</li>)}
        </ol>
      )}
    </div>
  );
}
