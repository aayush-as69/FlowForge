"use client";
import Link from "next/link";
import { useState } from "react";
import { Bot, CircleCheckBig, CircleX, Clock, Database, Globe, ServerCrash, ShieldAlert, UserCheck, Wrench, Plug, Activity, AlertTriangle, Blocks, CheckCircle2, ClipboardCheck, FilePlus2, Gauge, ListChecks, UserRound, Workflow as WorkflowIcon, BarChart3, RefreshCw, ArrowRight } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, CardHeader, Dot, EmptyState, ErrorState, PageHeader, Progress, Skeleton, StatusBadge, DeltaBadge, cn } from "@/components/ui";
import { AreaChart, BarChart, Donut } from "@/components/charts";
import { ActionTile, KpiCard, KpiSkeleton } from "@/components/dashboard-kpi";
import { fmtDateTime, relTime, titleCase } from "@/lib/format";
import { hoursLabel } from "@/lib/analytics";
import { comparableDaily, pctChange, previousPeriod, shortDate, summarize } from "@/lib/period";
import { humanAction } from "@/components/AuditTimeline";

const ACTOR = { ai: "blue", system: "slate", user: "orange", tool: "violet" };
const DOT = { ai: "bg-accent-500", system: "bg-slate-400", user: "bg-orange-500", tool: "bg-violet-500" };
const weekday = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short" });

function Row({ k, v }) {
  return <div className="flex justify-between gap-3"><dt className="text-slate-500">{k}</dt><dd className="tnum">{v}</dd></div>;
}

/** One column of labelled numbers; each term leads with an icon so rows can be told apart at a glance. */
function ObsGroup({ title, rows }) {
  return (
    <div><div className="text-[11px] font-semibold uppercase text-slate-500">{title}</div>
      <dl className="mt-2 space-y-1.5 text-sm">{rows.map(([Icon, label, value, tone]) => (
        <div key={label} className="flex items-center justify-between gap-2"><dt className="flex items-center gap-2 text-slate-500"><Icon aria-hidden="true" className={cn("size-3.5 shrink-0", tone || "text-slate-400")} strokeWidth={1.75} />{label}</dt><dd className="tnum">{value}</dd></div>
      ))}</dl>
    </div>
  );
}

function Observability({ state }) {
  return (
    <Card>
      <CardHeader title="Observability" subtitle="Workflow execution, agent actions, retries, interventions and API health" action={<Button size="sm" variant="ghost" onClick={state.reload}><RefreshCw className="size-3.5" aria-hidden />Refresh</Button>} />
      <Async state={state} skeletonRows={3}>
        {(o) => (
          <div className="grid gap-px bg-slate-100 sm:grid-cols-2 lg:grid-cols-4 [&>div]:bg-white [&>div]:p-4">
            <ObsGroup title="Workflow execution" rows={[
              [CircleCheckBig, "Completed", o.workflow_execution.completed, "text-emerald-600"],
              [CircleX, "Failed", o.workflow_execution.failed, "text-red-500"],
              [Clock, "Avg engine time", `${o.workflow_execution.avg_duration_s ?? "—"}s`]]} />
            <ObsGroup title="Agent & tool actions" rows={[
              ...Object.entries(o.agent_actions).map(([k, v]) => [k === "ai" ? Bot : k === "tool" ? Wrench : Gauge, `${titleCase(k)} events`, v]),
              [ServerCrash, "Tool failures", (o.tool_calls.error || 0) + (o.tool_calls.blocked || 0), "text-red-500"]]} />
            <ObsGroup title="Exceptions & humans" rows={[
              [ShieldAlert, "Exceptions", o.exceptions.total, "text-amber-600"],
              [RefreshCw, "Auto-retries", o.exceptions.retries],
              [UserCheck, "Human decisions", o.human_interventions]]} />
            <ObsGroup title="API (since start)" rows={[
              [Globe, "Requests", o.api.requests],
              [Gauge, "p50 / p95", `${o.api.p50_ms ?? "—"} / ${o.api.p95_ms ?? "—"} ms`],
              [Database, "4xx / 5xx", `${o.api.errors_4xx} / ${o.api.errors_5xx}`]]} />
          </div>
        )}
      </Async>
    </Card>
  );
}

function DashboardSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading dashboard">
      <Skeleton className="h-[72px] w-full rounded-xl" />
      <div className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6 [&>*]:min-w-0">{Array.from({ length: 6 }).map((_, i) => <KpiSkeleton key={i} />)}</div>
      <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0"><Skeleton className="h-64 rounded-xl lg:col-span-2" /><Skeleton className="h-64 rounded-xl" /></div>
      <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0"><Skeleton className="h-64 rounded-xl" /><Skeleton className="h-64 rounded-xl lg:col-span-2" /></div>
    </div>
  );
}

export default function Dashboard() {
  const { can } = useAuth();
  const state = useApi("/dashboard/summary", { interval: 4000 });
  const approvals = useApi(can("approvals:read") ? "/approvals?status=pending&page_size=4" : null, { interval: 6000 });
  const obsState = useApi("/dashboard/observability", { interval: 15000 });
  // Week-over-week comparison needs the analytics endpoint, which the API keeps from requesters (same gate as the Analytics page).
  const compare = can("exceptions:read");
  const wk = useApi(compare ? "/analytics/overview?days=7" : null, { interval: 30000 });
  const wk2 = useApi(compare ? "/analytics/overview?days=14" : null, { interval: 30000 });
  const [obs, setObs] = useState(false);

  const prev = wk.data && wk2.data ? previousPeriod(wk.data, wk2.data) : null;
  const cur = wk.data ? summarize(wk.data) : null;
  const daily = wk.data && wk2.data ? comparableDaily(wk.data, wk2.data) : null;
  const pendingTotal = approvals.data?.total ?? null;

  return (
    <>
      <PageHeader title="Operations dashboard" subtitle="Live view of every function FlowForge owns. Metrics are calculated from real workflow data."
        actions={<>
          <Button size="sm" onClick={() => setObs(!obs)} aria-expanded={obs}><Gauge className="size-3.5" aria-hidden />{obs ? "Hide" : "Show"} observability</Button>
          {can("requests:create") && <Button variant="primary" href="/functions/procurement"><FilePlus2 className="size-4" aria-hidden />New procurement request</Button>}
        </>} />
      {state.error && !state.data ? <Card><ErrorState error={state.error} onRetry={state.reload} title="Could not load the dashboard" /></Card>
        : state.loading && !state.data ? <DashboardSkeleton /> : state.data && (() => {
          const d = state.data;
          const m = d.metrics;
          const tp = d.throughput;
          const today = tp.at(-1)?.completed ?? 0, yesterday = tp.at(-2)?.completed;
          const spark = tp.map((x) => x.completed);
          const pending = pendingTotal ?? m.pending_review;
          const oldest = approvals.data?.items?.length ? approvals.data.items.at(-1) : null;
          const weekSeries = daily
            ? [{ name: "Last 7 days", values: daily.current.map((x) => x.completed), color: "#2563eb" }, { name: "Previous 7 days", values: daily.previous.map((x) => x.completed), color: "#94a3b8" }]
            : [{ name: "Completed", values: tp.map((x) => x.completed), color: "#2563eb" }];
          const weekLabels = (daily ? daily.current : tp).map((x) => weekday(x.date));
          const execTotal = obsState.data ? obsState.data.workflow_execution.completed + obsState.data.workflow_execution.failed : 0;
          const successAll = obsState.data && execTotal ? Math.round((obsState.data.workflow_execution.completed / execTotal) * 1000) / 10 : null;
          return (
            <div className="space-y-4">
              {can("approvals:read") && pending > 0 && (
                <div className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-gradient-to-r from-amber-50 to-white p-4" role="status">
                  <span className="grid size-10 shrink-0 place-items-center rounded-full bg-amber-100 text-amber-700"><ClipboardCheck className="size-5" aria-hidden /></span>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-semibold text-amber-900">{pending} approval{pending === 1 ? "" : "s"} waiting on a human</div>
                    <div className="text-xs text-amber-800/80">FlowForge has paused these workflows until someone decides.{oldest ? ` Oldest waiting: ${relTime(oldest.created_at)}.` : ""}</div>
                  </div>
                  <Button variant="primary" href="/approvals">Review approvals<ArrowRight className="size-4" aria-hidden /></Button>
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6 [&>*]:min-w-0">
                <KpiCard label="Active workflows" value={m.active_workflows} hint="running or waiting" tone="blue" icon={Activity} href="/workflows?status=active" />
                <KpiCard label="Completed today" value={m.completed_today} hint={`${m.completed_total} all-time`} tone="green" icon={CheckCircle2} href="/workflows?status=completed"
                  delta={yesterday === undefined ? undefined : pctChange(today, yesterday)} deltaLabel="vs yesterday" spark={spark} sparkLabel="Workflows completed per day, last 7 days" />
                <KpiCard label="Pending review" value={m.pending_review} hint="human decisions" tone={m.pending_review ? "amber" : "slate"} icon={ClipboardCheck} href={can("approvals:read") ? "/approvals" : undefined} />
                <KpiCard label="Open exceptions" value={m.open_exceptions} hint="need resolution" tone={m.open_exceptions ? "red" : "slate"} icon={AlertTriangle} href={can("exceptions:read") ? "/exceptions" : undefined} />
                <KpiCard label="Automation rate" value={`${m.automation_rate}%`} hint="all time, no human needed" tone="green" icon={Gauge}
                  delta={prev && cur ? pctChange(cur.automation_pct, prev.automation_pct) : undefined} deltaLabel="7d vs prior 7d" />
                <KpiCard label="Human intervention" value={`${m.human_intervention}%`} hint="all time, judgment only" tone="amber" icon={UserRound}
                  delta={prev && cur ? pctChange(cur.human_pct, prev.human_pct) : undefined} goodWhen="down" deltaLabel="7d vs prior 7d" />
              </div>

              <Card>
                <div className="grid gap-2 p-3 sm:grid-cols-2 xl:grid-cols-4">
                  {can("requests:create") && <ActionTile primary href="/functions/procurement" icon={FilePlus2} title="Start procurement" subtitle="Submit a new purchase request" />}
                  <ActionTile href="/builder" icon={Blocks} title="Open builder" subtitle="Design or edit a workflow" />
                  {can("approvals:read") && <ActionTile href="/approvals" icon={ClipboardCheck} title="Review approvals" subtitle="Decisions waiting on a human" count={pending || undefined} />}
                  {can("exceptions:read") && <ActionTile href="/exceptions" icon={AlertTriangle} title="Resolve exceptions" subtitle={m.open_exceptions ? `${m.open_exceptions} open` : "Nothing open"} />}
                  <ActionTile href="/workflows" icon={WorkflowIcon} title="Browse workflows" subtitle="Every run, with live status" />
                  {compare && <ActionTile href="/analytics" icon={BarChart3} title="Open analytics" subtitle="Trends, ROI and bottlenecks" />}
                  <ActionTile href="/action-center" icon={ListChecks} title="Action center" subtitle="Everything that needs a person" />
                </div>
              </Card>

              {obs && <Observability state={obsState} />}

              <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0">
                <Card className="lg:col-span-2">
                  <CardHeader title="Completed per day" subtitle={daily ? "Last 7 days against the 7 days before" : "Last 7 days"} />
                  <div className="p-4">
                    {spark.every((v) => v === 0) && (!daily || daily.previous.every((x) => x.completed === 0))
                      ? <EmptyState title="No completions in the last 7 days" hint="Completed workflows will chart here." action={<Button variant="primary" size="sm" href="/functions/procurement">Start procurement</Button>} />
                      : daily ? <AreaChart labels={weekLabels} series={weekSeries} height={210} label="Workflows completed per day, last 7 days against the previous 7" />
                        : <BarChart data={tp.map((x) => ({ label: weekday(x.date), value: x.completed }))} height={190} label="Workflows completed per day, last 7 days" />}
                  </div>
                </Card>
                <Card>
                  <CardHeader title="Workflow execution" subtitle="Outcomes of every run" />
                  <Async state={obsState} skeletonRows={3}>
                    {(o) => {
                      const ex = o.workflow_execution;
                      return (
                        <div className="space-y-4 p-4">
                          {ex.completed + ex.failed + m.active_workflows === 0 ? <EmptyState title="No executions yet" hint="Run a workflow to see success and failure counts." />
                            : <Donut size={120} label="Workflow outcomes" data={[{ label: "Completed", value: ex.completed, color: "#16a34a" }, { label: "Failed", value: ex.failed, color: "#dc2626" }, { label: "In flight", value: m.active_workflows, color: "#2563eb" }]} />}
                          {successAll !== null && <div><div className="mb-1 flex justify-between text-xs"><span className="text-slate-500">Success rate (all time)</span><span className="tnum font-medium text-slate-900">{successAll}%</span></div><Progress value={successAll} tone={successAll >= 90 ? "green" : successAll >= 70 ? "amber" : "red"} label="Success rate" /></div>}
                          <dl className="space-y-1 text-sm">
                            <Row k="Avg engine time" v={ex.avg_duration_s === null || ex.avg_duration_s === undefined ? "—" : `${ex.avg_duration_s}s`} />
                            <Row k="Slowest 5% (p95)" v={ex.p95_duration_s === null || ex.p95_duration_s === undefined ? "—" : `${ex.p95_duration_s}s`} />
                            {cur && <Row k="Started, last 7d" v={<span className="inline-flex items-center gap-2">{prev && <DeltaBadge value={pctChange(cur.started, prev.started)} />}{cur.started}</span>} />}
                            {cur && <Row k="Success, last 7d" v={<span className="inline-flex items-center gap-2">{prev && <DeltaBadge value={pctChange(cur.success_pct, prev.success_pct)} />}{cur.success_pct}%</span>} />}
                            {cur && <Row k="Avg approval wait" v={<span className="inline-flex items-center gap-2">{prev && <DeltaBadge value={pctChange(cur.avg_hours, prev.avg_hours)} goodWhen="down" />}{hoursLabel(cur.avg_hours)}</span>} />}
                          </dl>
                        </div>
                      );
                    }}
                  </Async>
                </Card>
              </div>

              <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0">
                {can("approvals:read") && (
                  <Card className={cn(pending > 0 && "border-amber-200 ring-1 ring-amber-100")}>
                    <CardHeader title={<span className="inline-flex items-center gap-2">Pending approvals{pending > 0 && <Badge tone="amber">{pending}</Badge>}</span>} subtitle="Where FlowForge is waiting for judgment" action={<Button size="sm" variant="ghost" href="/approvals">Open center<ArrowRight className="size-3.5" aria-hidden /></Button>} />
                    <Async state={approvals} skeletonRows={2} empty={Object.assign((x) => !x.items.length, { element: <EmptyState title="All clear" hint="No decisions waiting on a human." /> })}>
                      {(a) => <ul className="divide-y divide-slate-100">{a.items.map((x) => <li key={x.id}><Link href="/approvals" className="block px-4 py-2.5 hover:bg-amber-50/50"><div className="flex items-center gap-1.5"><Badge tone={x.level === 3 ? "orange" : "amber"}>L{x.level}</Badge><Badge>{x.assigned_role}</Badge><span className="text-[11px] text-slate-400">{relTime(x.created_at)}</span></div><div className="mt-1 line-clamp-2 text-sm text-slate-800">{x.title}</div></Link></li>)}</ul>}
                    </Async>
                  </Card>
                )}
                <Card className={can("approvals:read") ? "lg:col-span-2" : "lg:col-span-3"}>
                  <CardHeader title="Recent activity" subtitle="Audited actions by FlowForge, tools and people" action={can("audit:read") && <Button size="sm" variant="ghost" href="/audit">Audit trail<ArrowRight className="size-3.5" aria-hidden /></Button>} />
                  {d.recent_activity.length === 0 ? <EmptyState title="No activity yet" hint="Audited actions will appear here as workflows run." /> : (
                    <ul className="max-h-[420px] overflow-y-auto px-4 py-2">
                      {d.recent_activity.map((e, i) => (
                        <li key={e.id} className="relative flex items-start gap-3 py-2 pl-5">
                          {i < d.recent_activity.length - 1 && <span aria-hidden className="absolute bottom-[-8px] left-[3px] top-5 w-px bg-slate-200" />}
                          <span aria-hidden className={cn("absolute left-0 top-[14px] size-[7px] rounded-full ring-2 ring-white", DOT[e.actor_type] || "bg-slate-400")} />
                          <div className="min-w-0 flex-1 text-sm">
                            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                              <span className="font-medium text-slate-900">{humanAction(e.action)}</span>
                              <Badge tone={ACTOR[e.actor_type]}>{e.actor_type === "ai" ? "AI" : titleCase(e.actor_type)}</Badge>
                              {e.workflow && e.workflow_id && <Link href={`/workflows/${e.workflow_id}`} className="max-w-full truncate text-xs text-accent-600 hover:underline">{e.workflow}</Link>}
                            </div>
                            <div className="truncate text-xs text-slate-500">{e.actor}{e.reason ? ` — ${e.reason}` : ""}</div>
                          </div>
                          <span className="tnum shrink-0 pt-0.5 text-xs text-slate-400">{fmtDateTime(e.ts)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
              </div>

              <div className="grid gap-4 lg:grid-cols-3 [&>*]:min-w-0">
                <Card className="lg:col-span-2">
                  <CardHeader title="Active workflows" subtitle="Click to open the live execution view" action={<Button size="sm" variant="ghost" href="/workflows">All workflows<ArrowRight className="size-3.5" aria-hidden /></Button>} />
                  {d.active.length === 0 ? <EmptyState title="Nothing in flight" hint="Start a procurement request or run the demo to see FlowForge work." action={<Button variant="primary" size="sm" href="/functions/procurement">Start procurement</Button>} /> : (
                    <ul className="divide-y divide-slate-100">{d.active.map((w) => (
                      <li key={w.id}><Link href={`/workflows/${w.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 hover:bg-slate-50">
                        <span className="font-mono text-xs text-slate-400">WF-{1000 + w.id}</span><span className="min-w-0 flex-1 truncate text-sm font-medium">{w.title}</span>
                        <span className="hidden text-xs text-slate-500 sm:inline">{titleCase(w.current_step)}</span><StatusBadge status={w.status} /><span className="w-14 shrink-0 text-right text-xs text-slate-400">{relTime(w.created_at)}</span></Link></li>
                    ))}</ul>
                  )}
                </Card>
                <Card>
                  <CardHeader title="Connected systems" subtitle="Integration health" action={<Button size="sm" variant="ghost" href="/integrations">Manage<ArrowRight className="size-3.5" aria-hidden /></Button>} />
                  {d.integrations.length === 0 ? <EmptyState title="No integrations" hint="Connect systems to let workflows act on them." /> : (
                    <ul className="divide-y divide-slate-100">{d.integrations.map((i) => (
                      <li key={i.key}><Link href="/integrations" className="flex items-center gap-2 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"><Dot tone={i.status === "connected" ? "green" : i.status === "degraded" ? "amber" : "red"} /><span className="min-w-0 flex-1 truncate">{i.name}</span><StatusBadge status={i.status} /></Link></li>
                    ))}</ul>
                  )}
                </Card>
              </div>
            </div>
          );
        })()}
    </>
  );
}
