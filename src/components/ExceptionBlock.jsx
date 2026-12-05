"use client";
import { Badge, ProgressBar, SEVERITY_BAR, StatusBadge, cn } from "@/components/ui";
import { fmtTime } from "@/lib/format";

/** Severity from what the record says: not recoverable or failed is high; waiting on a person is medium; handled is low. */
export const severityOf = (e) => (!e.recoverable || e.status === "failed" ? "high" : ["awaiting_review", "escalated"].includes(e.status) ? "medium" : "low");
export const SEVERITY_LABEL = { high: "High", medium: "Medium", low: "Low" };

export default function ExceptionBlock({ e }) {
  const sev = severityOf(e);
  const trace = e.resolution_trace || [];
  const okSteps = trace.filter((t) => t.ok).length;
  return (
    <div className={cn("rounded-lg border border-slate-200 bg-white p-3", SEVERITY_BAR[sev])}>
      <div className="flex flex-wrap items-center gap-1.5"><Badge tone={{ high: "red", medium: "amber", low: "green" }[sev]}>{SEVERITY_LABEL[sev]} severity</Badge><span className="font-mono text-xs font-semibold text-slate-800">{e.code}</span><StatusBadge status={e.status} /><Badge>{e.category}</Badge><Badge tone={e.recoverable ? "green" : "red"}>{e.recoverable ? "recoverable" : "not recoverable"}</Badge><span className="text-[11px] text-slate-500">{e.attempts} attempt(s) · detected {fmtTime(e.detected_at)}</span></div>
      <p className="mt-1.5 text-sm text-slate-800">{e.message}</p>
      {trace.length > 0 && <div className="mt-2 flex items-center gap-2"><ProgressBar value={(okSteps / trace.length) * 100} tone={okSteps === trace.length ? "green" : "amber"} label="Resolution progress" className="w-32" /><span className="tnum text-[11px] text-slate-500">{okSteps}/{trace.length} recovery steps succeeded</span></div>}
      {e.resolution && <p className="mt-1 text-sm text-slate-600"><b>Resolution:</b> {e.resolution}{e.resolved_by && <span className="text-xs"> — {e.resolved_by}</span>}</p>}
      {e.resolution_trace?.length > 0 && (
        <ol className="mt-2 space-y-1 border-l-2 border-slate-200 pl-3">
          {e.resolution_trace.map((t, i) => <li key={i} className="text-xs text-slate-600"><span className={t.ok ? "text-emerald-600" : "text-red-600"}>{t.ok ? "✓" : "✕"}</span> <span className="font-mono text-[11px] text-slate-500">{t.action}</span> — {t.message}</li>)}
        </ol>
      )}
    </div>
  );
}

