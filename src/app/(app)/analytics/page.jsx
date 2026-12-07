"use client";
import { useState } from "react";
import { Activity, CheckCircle2, Clock, Gauge, PiggyBank, RefreshCw, TriangleAlert } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { hoursLabel, money } from "@/lib/analytics";
import { MAX_COMPARE_DAYS, MAX_DAYS, comparableDaily, compareLabel, parseDays, pctChange, previousPeriod, shortDate, summarize } from "@/lib/period";
import { Badge, Button, Card, CardHeader, DataTable, DeltaBadge, EmptyState, ErrorState, FilterBar, PageHeader, Progress, Segmented, Select, Skeleton, inputCls, cn } from "@/components/ui";
import { AreaChart, Donut } from "@/components/charts";
import { KpiCard, KpiSkeleton } from "@/components/dashboard-kpi";

const PRESETS = [{ key: "7", label: "7 days" }, { key: "30", label: "30 days" }, { key: "90", label: "90 days" }, { key: "custom", label: "Custom" }];

function RateBar({ label, value, tone = "blue", prev, goodWhen = "up" }) {
  return (
    <div>
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="text-slate-600">{label}</span>
        <span className="flex items-center gap-2">{prev !== undefined && prev !== null && pctChange(value, prev) !== null && <DeltaBadge value={pctChange(value, prev)} goodWhen={goodWhen} />}<span className="tnum font-medium">{value}%</span></span>
      </div>
      <div className="mt-1.5"><Progress value={value} tone={tone} label={label} /></div>
    </div>
  );
}

function AnalyticsSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading analytics">
      <div className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6 [&>*]:min-w-0">{Array.from({ length: 6 }).map((_, i) => <KpiSkeleton key={i} />)}</div>
      <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0"><Skeleton className="h-72 rounded-xl lg:col-span-2" /><Skeleton className="h-72 rounded-xl" /></div>
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0"><Skeleton className="h-56 rounded-xl" /><Skeleton className="h-56 rounded-xl" /></div>
    </div>
  );
}

const fmtPct = (v) => (v === null || v === undefined ? "—" : `${v}%`);

export default function Analytics() {
  const [preset, setPreset] = useState("30");
  const [customText, setCustomText] = useState("14");
  const [customDays, setCustomDays] = useState(14);
  const [fn, setFn] = useState("");
  const [customError, setCustomError] = useState(null);

  const days = preset === "custom" ? customDays : Number(preset);
  const canCompare = days <= MAX_COMPARE_DAYS;
  const q = fn ? `&function=${encodeURIComponent(fn)}` : "";
  const cur = useApi(`/analytics/overview?days=${days}${q}`, { interval: 30000 });
  const dbl = useApi(canCompare ? `/analytics/overview?days=${days * 2}${q}` : null, { interval: 30000 });
  const fns = useApi("/functions");
  const fnOptions = [{ value: "", label: "All functions" }, ...(fns.data || []).filter((f) => f.status === "active").map((f) => ({ value: f.key, label: f.name }))];

  const applyCustom = (e) => {
    e?.preventDefault();
    const n = parseDays(customText);
    if (n === null) { setCustomError(`Enter a whole number of days from 1 to ${MAX_DAYS}.`); return; }
    setCustomError(null);
    setCustomDays(n);
  };
  const reloadAll = () => { cur.reload(); if (canCompare) dbl.reload(); };

  const matches = (d, n) => d && d.window_days === n && (d.function || "") === fn;
  const ready = matches(cur.data, days);
  const d = ready ? cur.data : null;
  const dblReady = canCompare && matches(dbl.data, days * 2) ? dbl.data : null;
  const prevRaw = d && dblReady ? previousPeriod(d, dblReady) : null;
  const prev = prevRaw && prevRaw.started > 0 ? prevRaw : null; // nothing ran before this range: no baseline to compare with
  const daily = d && dblReady ? comparableDaily(d, dblReady) : null;
  const s = d ? summarize(d) : null;
  const rangeText = `Last ${days} day${days === 1 ? "" : "s"}`;
  const fnName = fn ? (fnOptions.find((o) => o.value === fn)?.label || fn) : "all functions";

  return (
    <>
      <PageHeader title="Analytics" subtitle="How much work FlowForge handled, where people are the bottleneck, what goes wrong most, and an estimate of the effort saved."
        actions={<Button size="sm" onClick={reloadAll}><RefreshCw className={cn("size-3.5", (cur.loading || dbl.loading) && "animate-spin")} aria-hidden />Refresh</Button>} />
      <FilterBar>
        <Segmented label="Date range" value={preset} onChange={(k) => { setPreset(k); setCustomError(null); }} options={PRESETS} />
        {preset === "custom" && (
          <form onSubmit={applyCustom} className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-sm text-slate-600">Last
              <input inputMode="numeric" aria-label="Custom range in days" aria-invalid={customError ? true : undefined} value={customText} onChange={(e) => setCustomText(e.target.value)} className={cn(inputCls, "!w-20 text-center")} />
              days</label>
            <Button type="submit" size="sm" variant="primary">Apply</Button>
          </form>
        )}
        <Select label="Business function" value={fn} onChange={setFn} options={fnOptions} className="!w-auto" />
        <span className="ml-auto text-xs text-slate-500">{rangeText} · {fnName}{canCompare ? ` · ${compareLabel(days)}` : ""}</span>
      </FilterBar>
      {customError && <p role="alert" className="-mt-2 mb-3 text-xs text-red-600">{customError}</p>}
      {!canCompare && <p className="-mt-2 mb-3 text-xs text-slate-500">Previous-period comparison is available for ranges up to {MAX_COMPARE_DAYS} days, because it needs twice the range from the API.</p>}

      {cur.error ? <Card><ErrorState error={cur.error} onRetry={reloadAll} title="Could not load analytics" /></Card>
        : !d ? <AnalyticsSkeleton /> : d.volume.started === 0 ? (
          <Card><EmptyState title={`No workflows in the last ${days} day${days === 1 ? "" : "s"}`} hint={fn ? `Nothing ran for ${fnName} in this range. Try a longer range or all functions.` : "Start a procurement request or widen the range to see analytics."}
            action={<div className="flex gap-2">{days < 90 && <Button size="sm" onClick={() => { setPreset("90"); }}>Show 90 days</Button>}{fn && <Button size="sm" onClick={() => setFn("")}>All functions</Button>}</div>} /></Card>
        ) : (() => {
          const r = d.roi, v = d.volume;
          const dailyNote = days > d.daily.length ? `Showing the most recent ${d.daily.length} days` : null;
          const completedSpark = d.daily.map((x) => x.completed);
          const chartLabels = d.daily.map((x) => shortDate(x.date));
          const series = daily
            ? [{ name: rangeText, values: daily.current.map((x) => x.completed), color: "#2563eb" }, { name: `Previous ${days} day${days === 1 ? "" : "s"}`, values: daily.previous.map((x) => x.completed), color: "#94a3b8" }]
            : [{ name: "Completed", values: d.daily.map((x) => x.completed), color: "#2563eb" }];
          const maxLat = Math.max(0.0001, ...d.approval_latency.by_role.map((x) => x.avg_hours));
          const rows = [
            { key: "started", label: "Started", cur: s.started, prev: prev?.started, fmt: (x) => x },
            { key: "completed", label: "Completed", cur: s.completed, prev: prev?.completed, fmt: (x) => x },
            { key: "failed", label: "Failed", cur: s.failed, prev: prev?.failed, fmt: (x) => x, goodWhen: "down" },
            { key: "success", label: "Success rate", cur: s.success_pct, prev: prev?.success_pct, fmt: fmtPct },
            { key: "auto", label: "Automation rate", cur: s.automation_pct, prev: prev?.automation_pct, fmt: fmtPct },
            { key: "human", label: "Human intervention", cur: s.human_pct, prev: prev?.human_pct, fmt: fmtPct, goodWhen: "down" },
            { key: "exc", label: "Exception rate", cur: s.exception_pct, prev: prev?.exception_pct, fmt: fmtPct, goodWhen: "down" },
            { key: "wait", label: "Avg approval wait", cur: s.avg_hours, prev: prev?.avg_hours, fmt: hoursLabel, goodWhen: "down" },
            { key: "sav", label: "Estimated savings", cur: s.savings, prev: prev?.savings, fmt: (x) => money(x, r.currency) },
            { key: "hrs", label: "Hours saved", cur: s.hours_saved, prev: prev?.hours_saved, fmt: (x) => x },
          ];
          const delta = (key) => (prev ? pctChange(rows.find((x) => x.key === key).cur, rows.find((x) => x.key === key).prev) : undefined);
          const dl = prev ? compareLabel(days) : undefined;
          return (
            <div className={cn("space-y-4 transition-opacity", cur.loading && "opacity-70")}>
              <div className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6 [&>*]:min-w-0">
                <KpiCard label="Workflows started" value={v.started} hint={`${v.completed} completed · ${v.failed} failed`} icon={Activity} tone="blue" delta={delta("started")} deltaLabel={dl} spark={completedSpark} sparkLabel="Completed per day" />
                <KpiCard label="Success rate" value={`${d.rates.success_pct}%`} hint="Completed vs failed" icon={CheckCircle2} tone="green" delta={delta("success")} deltaLabel={dl} />
                <KpiCard label="Automation rate" value={`${d.rates.automation_pct}%`} hint="Completed with no human decision" icon={Gauge} tone="green" delta={delta("auto")} deltaLabel={dl} />
                <KpiCard label="Exception rate" value={`${d.rates.exception_pct}%`} hint="Workflows that hit an exception" icon={TriangleAlert} tone={d.rates.exception_pct > 20 ? "amber" : "slate"} delta={delta("exc")} goodWhen="down" deltaLabel={dl} />
                <KpiCard label="Avg approval wait" value={hoursLabel(d.approval_latency.avg_hours)} hint={d.approval_latency.slowest_role ? `Slowest: ${d.approval_latency.slowest_role.role}` : "No decisions yet"} icon={Clock} delta={delta("wait")} goodWhen="down" deltaLabel={dl} />
                <KpiCard label="Estimated savings" value={money(r.savings, r.currency)} hint={`${r.hours_saved} hours saved`} icon={PiggyBank} tone="green" delta={delta("sav")} deltaLabel={dl} />
              </div>

              <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0">
                <Card className="lg:col-span-2">
                  <CardHeader title="Completed per day" subtitle={daily ? `${rangeText} against the ${days} days before. Hover for values.` : `${dailyNote ? dailyNote + ". " : ""}Hover for values.`}
                    action={!prevRaw && canCompare && !dbl.error ? <Badge>Loading comparison</Badge> : undefined} />
                  <div className="p-4">
                    {completedSpark.every((x) => x === 0) ? <EmptyState title="Nothing completed in this range" hint="Workflows that finish will show up here." />
                      : <AreaChart labels={chartLabels} series={series} height={230} label={`Workflows completed per day, ${rangeText.toLowerCase()}`} />}
                  </div>
                </Card>
                <Card>
                  <CardHeader title="Execution outcomes" subtitle="Success and failure in this range" />
                  <div className="space-y-4 p-4">
                    <Donut size={120} label="Workflow outcomes" data={[{ label: "Completed", value: v.completed, color: "#16a34a" }, { label: "Failed", value: v.failed, color: "#dc2626" }, { label: "Cancelled", value: v.cancelled, color: "#94a3b8" }, { label: "In progress", value: v.in_progress, color: "#2563eb" }]} />
                    <dl className="space-y-1 text-sm">
                      <div className="flex justify-between"><dt className="text-slate-500">Success rate</dt><dd className="tnum font-medium text-emerald-700">{d.rates.success_pct}%</dd></div>
                      <div className="flex justify-between"><dt className="text-slate-500">Failure rate</dt><dd className="tnum font-medium text-red-700">{v.completed + v.failed ? Math.round((100 - d.rates.success_pct) * 10) / 10 : 0}%</dd></div>
                      <div className="flex justify-between"><dt className="text-slate-500">Avg run time</dt><dd className="tnum">{d.avg_duration_s === null || d.avg_duration_s === undefined ? "—" : `${d.avg_duration_s}s`}</dd></div>
                    </dl>
                  </div>
                </Card>
              </div>

              <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
                <Card>
                  <CardHeader title="Rates" subtitle={prev ? `Change is relative, ${compareLabel(days)}` : undefined} />
                  <div className="space-y-4 p-4">
                    <RateBar label="Success (completed vs failed)" value={d.rates.success_pct} tone="green" prev={prev?.success_pct} />
                    <RateBar label="Automation" value={d.rates.automation_pct} prev={prev?.automation_pct} />
                    <RateBar label="Human intervention" value={d.rates.human_intervention_pct} tone="amber" prev={prev?.human_pct} goodWhen="down" />
                    <RateBar label="Exceptions" value={d.rates.exception_pct} tone="red" prev={prev?.exception_pct} goodWhen="down" />
                  </div>
                </Card>
                <Card>
                  <CardHeader title="Trend comparison" subtitle={prev ? `${rangeText} against the ${days} days before` : prevRaw ? "Nothing ran in the previous period, so there is no baseline" : canCompare ? (dbl.error ? "Previous period could not be loaded" : "Loading previous period") : "Not available for this range"}
                    action={dbl.error && canCompare ? <Button size="sm" variant="ghost" onClick={dbl.reload}>Retry</Button> : undefined} />
                  <DataTable dense rowKey="key" columns={[
                    { key: "label", header: "Metric", className: "text-slate-700" },
                    { key: "cur", header: "This period", align: "right", render: (x) => x.fmt(x.cur) },
                    { key: "prev", header: "Previous", align: "right", render: (x) => (!prevRaw && canCompare && !dbl.error ? <Skeleton className="ml-auto h-3 w-10" /> : x.prev === undefined ? "—" : x.fmt(x.prev)) },
                    { key: "chg", header: "Change", align: "right", render: (x) => (x.prev === undefined ? "—" : <DeltaBadge value={pctChange(x.cur, x.prev)} goodWhen={x.goodWhen} />) },
                  ]} rows={rows} />
                </Card>
              </div>

              <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
                <Card>
                  <CardHeader title="Approval bottleneck" subtitle="Average time from request to decision, by role" />
                  {d.approval_latency.by_role.length === 0 ? <EmptyState title="No decided approvals" hint="Nothing was approved or rejected in this period." /> : (
                    <ul className="divide-y divide-slate-100">
                      {d.approval_latency.by_role.map((x, i) => (
                        <li key={x.role} className="px-4 py-2.5 text-sm">
                          <div className="flex justify-between"><span className="capitalize text-slate-700">{x.role} <span className="text-slate-400">({x.count})</span>{i === 0 && d.approval_latency.by_role.length > 1 && <Badge tone="amber" className="ml-2">Slowest</Badge>}</span><span className="tnum font-medium">{hoursLabel(x.avg_hours)}</span></div>
                          <div className="mt-1.5"><Progress value={(x.avg_hours / maxLat) * 100} tone={i === 0 ? "amber" : "blue"} label={`${x.role} average wait`} /></div>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
                <Card>
                  <CardHeader title="Most common failure reasons" subtitle="Exceptions raised, and how many were recovered" />
                  {d.failure_reasons.length === 0 ? <EmptyState title="No exceptions" hint="Nothing went wrong in this period." /> : (
                    <ul className="divide-y divide-slate-100">
                      {d.failure_reasons.map((x) => (
                        <li key={x.code} className="px-4 py-2.5 text-sm">
                          <div className="flex justify-between gap-3"><span className="min-w-0 truncate font-mono text-xs text-slate-700">{x.code}</span><span className="tnum shrink-0 text-slate-600">{x.count} · {x.recovered} recovered</span></div>
                          <div className="mt-1.5"><Progress value={x.count ? (x.recovered / x.count) * 100 : 0} tone="green" label={`${x.code} recovered`} /></div>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
              </div>

              <Card>
                <CardHeader title="Estimated savings" subtitle="An estimate from the assumptions below, not billing data" />
                <div className="grid gap-px bg-slate-100 sm:grid-cols-2 lg:grid-cols-4 [&>div]:bg-white [&>div]:p-4">
                  <div><div className="text-[11px] font-semibold uppercase text-slate-500">Manual cost avoided</div><div className="tnum mt-1 text-xl font-semibold">{money(r.manual_cost, r.currency)}</div></div>
                  <div><div className="text-[11px] font-semibold uppercase text-slate-500">FlowForge cost</div><div className="tnum mt-1 text-xl font-semibold">{money(r.total_cost, r.currency)}</div><div className="mt-1 text-xs text-slate-500">AI {money(r.ai_cost, r.currency)} · API {money(r.api_cost, r.currency)} · Human {money(r.human_cost, r.currency)}</div></div>
                  <div><div className="text-[11px] font-semibold uppercase text-slate-500">Estimated savings</div><div className="mt-1 flex flex-wrap items-center gap-2"><span className="tnum text-xl font-semibold text-emerald-700">{money(r.savings, r.currency)}</span>{prev && pctChange(r.savings, prev.savings) !== null && <DeltaBadge value={pctChange(r.savings, prev.savings)} />}</div></div>
                  <div><div className="text-[11px] font-semibold uppercase text-slate-500">Hours saved</div><div className="mt-1 flex flex-wrap items-center gap-2"><span className="tnum text-xl font-semibold">{r.hours_saved}</span>{prev && pctChange(r.hours_saved, prev.hours_saved) !== null && <DeltaBadge value={pctChange(r.hours_saved, prev.hours_saved)} />}</div></div>
                </div>
                <details className="border-t border-slate-100 p-4 text-xs text-slate-600">
                  <summary className="cursor-pointer font-medium">Assumptions used</summary>
                  <p className="mt-2">{r.assumptions.manual_minutes_per_request} min of manual work per request at {money(r.assumptions.hourly_cost, r.currency)}/h; {r.assumptions.human_review_minutes} min per human review; {money(r.assumptions.llm_call_cost, r.currency)} per model call; {money(r.assumptions.tool_call_cost, r.currency)} per tool call. Change them with the ROI_* environment variables.</p>
                </details>
              </Card>
            </div>
          );
        })()}
    </>
  );
}
