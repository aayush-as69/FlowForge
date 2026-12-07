"use client";
import { Check, CircleAlert, CircleCheck, CircleDashed, CircleDot, CircleSlash } from "lucide-react";
import { Badge, cn } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";

/** Small shared pieces for the Action center, Approvals, Exceptions and Audit pages. */

const PRIORITY = {
  urgent: { tone: "red", label: "Urgent", dot: "bg-red-500", stripe: "border-l-red-500", bg: "bg-red-50/40" },
  high: { tone: "orange", label: "High", dot: "bg-orange-500", stripe: "border-l-orange-400", bg: "" },
  normal: { tone: "blue", label: "Normal", dot: "bg-accent-500", stripe: "border-l-accent-400", bg: "" },
  low: { tone: "slate", label: "Low", dot: "bg-slate-400", stripe: "border-l-slate-300", bg: "" },
};
export const priorityStyle = (p) => PRIORITY[p] || PRIORITY.normal;

export function PriorityBadge({ level }) {
  const p = priorityStyle(level);
  return (
    <Badge tone={p.tone}>
      <span className={cn("size-1.5 rounded-full", p.dot, level === "urgent" && "animate-pulse")} />{p.label}
    </Badge>
  );
}

export function CheckBox({ checked, onChange, label, disabled, indeterminate }) {
  return (
    <input type="checkbox" aria-label={label} checked={checked} disabled={disabled}
      ref={(el) => { if (el) el.indeterminate = Boolean(indeterminate) && !checked; }}
      onChange={(e) => onChange(e.target.checked)}
      className="size-4 shrink-0 cursor-pointer rounded border-slate-300 accent-accent-600 disabled:cursor-not-allowed disabled:opacity-40" />
  );
}

const DOT = { blue: "bg-accent-500", slate: "bg-slate-400", amber: "bg-amber-500", orange: "bg-orange-500", green: "bg-emerald-500", red: "bg-red-500" };

/** Vertical timeline. items: [{ key, label, at, actor, detail, tone, state: done|current|pending }]. */
export function VerticalTimeline({ items }) {
  return (
    <ol className="relative space-y-4 pl-6">
      <span aria-hidden className="absolute bottom-1 left-[7px] top-1 w-px bg-slate-200" />
      {items.map((it) => (
        <li key={it.key} className="relative">
          <span aria-hidden className={cn("absolute -left-6 top-0.5 grid size-[15px] place-items-center rounded-full ring-4 ring-white",
            it.state === "pending" ? "bg-slate-200" : DOT[it.tone] || DOT.slate, it.state === "current" && "animate-pulse")}>
            {it.state === "done" && <Check className="size-2.5 text-white" strokeWidth={3} />}
          </span>
          <div className={cn("text-sm font-medium", it.state === "pending" ? "text-slate-400" : "text-slate-900")}>{it.label}</div>
          <div className="text-xs text-slate-500">
            {[it.actor, it.at ? fmtDateTime(it.at) : null].filter(Boolean).join(" · ")}
          </div>
          {it.detail && <p className="mt-0.5 text-xs text-slate-600">{it.detail}</p>}
        </li>
      ))}
    </ol>
  );
}

const STAGE_ICON = { done: CircleCheck, current: CircleDot, pending: CircleDashed, skipped: CircleSlash, failed: CircleAlert };
const STAGE_TONE = { done: "text-emerald-600", current: "text-accent-600", pending: "text-slate-300", skipped: "text-slate-300", failed: "text-red-600" };

/** Horizontal lifecycle: stages [{ key, label, state }] (detected, retry, outcome). */
export function Stepper({ stages, outcomeTone }) {
  return (
    <ol className="flex items-center gap-1.5" aria-label="Exception lifecycle">
      {stages.map((s, i) => {
        const Icon = STAGE_ICON[s.state];
        const tone = s.key === "outcome" && s.state === "current" ? (outcomeTone === "amber" ? "text-amber-500" : "text-accent-600") : STAGE_TONE[s.state];
        return (
          <li key={s.key} className="flex items-center gap-1.5">
            <span className={cn("inline-flex items-center gap-1 text-xs", s.state === "pending" || s.state === "skipped" ? "text-slate-400" : "text-slate-700")}>
              <Icon className={cn("size-4", tone)} aria-hidden />{s.label}
            </span>
            {i < stages.length - 1 && <span aria-hidden className="h-px w-3 bg-slate-300" />}
          </li>
        );
      })}
    </ol>
  );
}
