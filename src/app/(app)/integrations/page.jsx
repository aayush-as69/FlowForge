"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, ConfirmDialog, Dot, PageHeader, ProviderMark, Stat, useToast } from "@/components/ui";
import { relTime } from "@/lib/format";

function IntegrationCard({ i, canManage, onChange }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [ask, setAsk] = useState(false);
  const toast = useToast();
  async function run(kind, body) {
    setBusy(kind); setError(null);
    try { await api(`/integrations/${i.key}${kind === "check" ? "/check" : ""}`, { method: kind === "check" ? "POST" : "PATCH", body }); await onChange(); toast(kind === "check" ? `${i.name}: health check complete.` : `${i.name} ${body.status}.`, { tone: "success" }); }
    catch (e) { setError(e.message); } finally { setBusy(null); }
  }
  const tone = i.status === "connected" ? "green" : i.status === "degraded" ? "amber" : "red";
  return (
    <Card className="p-4 transition-shadow hover:shadow-md">
      <ConfirmDialog open={ask} tone="danger" title={`Disconnect ${i.name}?`} description="Workflows that need it will raise exceptions until it is reconnected." confirmLabel="Disconnect" onCancel={() => setAsk(false)} onConfirm={() => { setAsk(false); run("patch", { status: "disconnected" }); }} />
      <div className="flex items-start justify-between gap-2"><ProviderMark name={i.provider} seed={i.name.length} /><div className="min-w-0 flex-1"><div className="flex items-center gap-2"><Dot tone={tone} pulse={i.status === "connected"} /><h2 className="text-sm font-semibold">{i.name}</h2></div><div className="mt-0.5 text-xs text-slate-500">{i.provider}</div></div><Badge tone={tone === "green" ? "green" : tone === "amber" ? "amber" : "red"}>{i.status === "connected" ? "● Connected" : i.status === "degraded" ? "Degraded" : "○ Disconnected"}</Badge></div>
      <p className="mt-2 text-sm text-slate-600">{i.description}</p>
      <div className="mt-2 flex flex-wrap gap-1">{i.capabilities.map((c) => <Badge key={c}>{c}</Badge>)}</div>
      <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-center">
        <div><dd className="tnum text-sm font-semibold">{i.latency_ms ?? "—"}{i.latency_ms ? " ms" : ""}</dd><dt className="text-[11px] text-slate-500">latency</dt></div>
        <div><dd className="tnum text-sm font-semibold">{i.calls_total}</dd><dt className="text-[11px] text-slate-500">calls</dt></div>
        <div><dd className={`tnum text-sm font-semibold ${i.failures_total ? "text-red-600" : ""}`}>{i.failures_total}</dd><dt className="text-[11px] text-slate-500">failures</dt></div>
      </dl>
      <div className="mt-3 flex items-center justify-between gap-2"><span className="text-[11px] text-slate-400">Mode: {i.mode} adapter · checked {relTime(i.last_checked_at)}</span></div>
      {error && <div role="alert" className="mt-2 text-xs text-red-600">{error}</div>}
      {canManage && (
        <div className="mt-3 flex gap-2">
          <Button size="sm" loading={busy === "check"} onClick={() => run("check")}>Run health check</Button>
          {i.status === "disconnected" ? <Button size="sm" variant="primary" loading={busy === "patch"} onClick={() => run("patch", { status: "connected" })}>Reconnect</Button>
            : <Button size="sm" variant="danger" loading={busy === "patch"} onClick={() => setAsk(true)}>Disconnect</Button>}
        </div>
      )}
    </Card>
  );
}

export default function Integrations() {
  const { can } = useAuth();
  const state = useApi("/integrations", { interval: 8000 });
  return (
    <>
      <PageHeader title="Integrations" subtitle="Enterprise systems FlowForge acts through. The MVP uses realistic simulated adapters behind the same interface a live API would implement. Disconnect one to watch the exception engine respond." />
      <Async state={state} skeletonRows={4}>
        {(list) => (<>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Connected" value={list.filter((i) => i.status === "connected").length} tone="green" />
            <Stat label="Degraded" value={list.filter((i) => i.status === "degraded").length} tone="amber" />
            <Stat label="Disconnected" value={list.filter((i) => i.status === "disconnected").length} tone="red" />
            <Stat label="Total calls" value={list.reduce((a, i) => a + (i.calls_total || 0), 0)} />
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{list.map((i) => <IntegrationCard key={i.key} i={i} canManage={can("integrations:manage")} onChange={state.reload} />)}</div></>)}
      </Async>
    </>
  );
}
