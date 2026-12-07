"use client";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { DeltaBadge, Skeleton, cn } from "@/components/ui";
import { Sparkline } from "@/components/charts";

const TONE = {
  slate: { value: "text-slate-900", chip: "bg-slate-100 text-slate-600", spark: "#64748b" },
  blue: { value: "text-slate-900", chip: "bg-accent-50 text-accent-600", spark: "#2563eb" },
  green: { value: "text-slate-900", chip: "bg-emerald-50 text-emerald-600", spark: "#16a34a" },
  amber: { value: "text-amber-700", chip: "bg-amber-50 text-amber-600", spark: "#d97706" },
  red: { value: "text-red-700", chip: "bg-red-50 text-red-600", spark: "#dc2626" },
};

/**
 * KPI card: label, big value, optional change chip (DeltaBadge) with what it is compared to, optional sparkline.
 * `delta` is a percentage change (or null when there is nothing to compare with); `goodWhen` says which direction is good.
 */
export function KpiCard({ label, value, hint, tone = "slate", icon: Icon, href, delta, deltaAbs, goodWhen = "up", deltaLabel, spark, sparkLabel }) {
  const t = TONE[tone];
  const hasDelta = delta !== undefined;
  const body = (
    <div className={cn("group flex h-full flex-col rounded-xl border border-slate-200 bg-surface p-4 shadow-[0_1px_2px_rgba(15,23,42,.04)] transition-[transform,box-shadow,border-color]", href && "hover:-translate-y-px hover:border-slate-300 hover:shadow-md")}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
        {Icon && <span className={cn("grid size-7 shrink-0 place-items-center rounded-lg", t.chip)}><Icon className="size-4" aria-hidden /></span>}
      </div>
      <div className={cn("tnum mt-2 text-[28px] font-semibold leading-none tracking-tight", t.value)}>{value}</div>
      <div className="mt-2 flex min-h-[20px] flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
        {hasDelta && (delta === null ? <span className="text-slate-500">No earlier data</span> : deltaAbs !== undefined ? <DeltaBadge value={deltaAbs} goodWhen={goodWhen} suffix="" signed /> : <DeltaBadge value={delta} goodWhen={goodWhen} />)}
        <span className="min-w-0">{hasDelta && deltaLabel ? deltaLabel : hint}</span>
      </div>
      {hasDelta && deltaLabel && hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
      {spark && spark.length > 1 && <div className="mt-auto pt-3"><Sparkline values={spark} color={t.spark} label={sparkLabel || `${label} trend`} /></div>}
    </div>
  );
  return href ? <Link href={href} className="block rounded-xl focus-visible:outline-offset-2">{body}</Link> : body;
}

export function KpiSkeleton() {
  return (
    <div className="rounded-xl border border-slate-200 bg-surface p-4" aria-hidden>
      <div className="flex justify-between"><Skeleton className="h-3 w-24" /><Skeleton className="size-7 rounded-lg" /></div>
      <Skeleton className="mt-3 h-7 w-16" />
      <Skeleton className="mt-3 h-4 w-28" />
      <Skeleton className="mt-4 h-7 w-full" />
    </div>
  );
}

/** A tile that links somewhere: icon, title, one-line subtitle, optional count badge. */
export function ActionTile({ href, icon: Icon, title, subtitle, count, primary }) {
  return (
    <Link href={href} className={cn("group flex items-center gap-3 rounded-lg border p-3 transition-colors", primary ? "border-accent-600 bg-accent-600 text-white hover:bg-accent-700" : "border-slate-200 bg-surface hover:border-slate-300 hover:bg-slate-50")}>
      <span className={cn("grid size-9 shrink-0 place-items-center rounded-lg", primary ? "bg-white/15 text-white" : "bg-accent-50 text-accent-600")}><Icon className="size-[18px]" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-sm font-medium", primary ? "text-white" : "text-slate-900")}>{title}</span>
        <span className={cn("block truncate text-xs", primary ? "text-accent-100" : "text-slate-500")}>{subtitle}</span>
      </span>
      {count ? <span className="tnum rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">{count}</span> : <ArrowRight aria-hidden className={cn("size-4 shrink-0 transition-transform group-hover:translate-x-0.5", primary ? "text-white/80" : "text-slate-400")} />}
    </Link>
  );
}
