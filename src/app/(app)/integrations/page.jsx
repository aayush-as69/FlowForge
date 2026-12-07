"use client";
import { useCallback, useState } from "react";
import { Activity, Info, Plug, PlugZap, Settings2 } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, EmptyState, FilterBar, Kv, PageHeader, SearchInput, Segmented, Stat, cn } from "@/components/ui";
import { ConfirmDialog, Modal, useToast } from "@/components/overlay";
import { relTime } from "@/lib/format";
import { envHelpFor, failureRate, filterIntegrations, integrationState, isNative, monogram } from "@/lib/ops";

// Brand-neutral logo colours per integration key; the mark is an inline SVG monogram (no external images).
const HUES = { erp: "#0F6CBD", vendor_db: "#7C3AED", hr: "#EA580C", crm: "#0891B2", email: "#2563EB", accounting: "#059669", documents: "#0D9488", market_intel: "#DB2777" };

function Logo({ i, size = 40 }) {
  const c = HUES[i.key] || "#475569";
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" role="img" aria-label={`${i.name} logo`} className="shrink-0">
      <rect width="40" height="40" rx="10" fill={c} opacity="0.12" />
      <rect x="1" y="1" width="38" height="38" rx="9" fill="none" stroke={c} strokeOpacity="0.35" />
      <text x="20" y="25" textAnchor="middle" fontSize="15" fontWeight="700" fontFamily="system-ui, sans-serif" fill={c}>{monogram(i.name)}</text>
    </svg>
  );
}

function StateBadge({ i }) {
  const s = integrationState(i);
  const dot = { green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500" }[s.tone];
  return <Badge tone={s.tone}><span className={cn("size-1.5 rounded-full", dot, s.key === "live" && "animate-pulse")} />{s.label}</Badge>;
}

function Tile({ i, canManage, busy, onCheck, onToggle, onDetails }) {
  const s = integrationState(i);
  const fr = failureRate(i);
  return (
    <Card className={cn("flex min-w-0 flex-col p-4 transition-shadow hover:shadow-md", s.key === "disconnected" && "bg-slate-50/70")}>
      <div className="flex items-start gap-3">
        <Logo i={i} />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-slate-900">{i.name}</h2>
          <div className="text-xs text-slate-500">{i.provider}</div>
        </div>
      </div>
      <div className="mt-3"><StateBadge i={i} /></div>
      <p className="mt-2 text-sm text-slate-600">{i.description}</p>
      <div className="mt-2 flex flex-wrap gap-1">{i.capabilities.map((c) => <Badge key={c}>{c}</Badge>)}</div>
      <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-center">
        <div><dd className="tnum text-sm font-semibold text-slate-900">{i.latency_ms ? `${i.latency_ms} ms` : "—"}</dd><dt className="text-xs text-slate-500">latency</dt></div>
        <div><dd className="tnum text-sm font-semibold text-slate-900">{i.calls_total}</dd><dt className="text-xs text-slate-500">calls</dt></div>
        <div><dd className={cn("tnum text-sm font-semibold", i.failures_total ? "text-red-600" : "text-slate-900")}>{i.failures_total}{i.failures_total > 0 && <span className="ml-0.5 text-xs font-normal text-slate-500">({fr}%)</span>}</dd><dt className="text-xs text-slate-500">failures</dt></div>
      </dl>
      <div className="mt-3 text-xs text-slate-500">{i.mode === "live" ? "Live" : "Simulated"} adapter · checked {relTime(i.last_checked_at)}</div>
      <div className="mt-auto flex flex-wrap gap-2 pt-3">
        <Button size="sm" onClick={() => onDetails(i)}><Info className="size-3" aria-hidden />Details</Button>
        {canManage && <>
          <Button size="sm" loading={busy === `${i.key}:check`} onClick={() => onCheck(i)}><Activity className="size-3" aria-hidden />Run health check</Button>
          {s.key === "disconnected"
            ? <Button size="sm" variant="primary" loading={busy === `${i.key}:patch`} onClick={() => onToggle(i, true)}><Plug className="size-3" aria-hidden />Reconnect</Button>
            : <Button size="sm" variant="danger" loading={busy === `${i.key}:patch`} onClick={() => onToggle(i, false)}><PlugZap className="size-3" aria-hidden />Disconnect</Button>}
        </>}
      </div>
    </Card>
  );
}

function Details({ i, canManage, busy, onCheck, onToggle }) {
  const help = envHelpFor(i.key);
  const s = integrationState(i);
  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3"><Logo i={i} size={48} /><div className="min-w-0"><StateBadge i={i} /><p className="mt-1 text-sm text-slate-600">{i.description}</p></div></div>
      <dl className="rounded-md px-3 ring-1 ring-inset ring-slate-200 divide-y divide-slate-100">
        <Kv label="Provider">{i.provider}</Kv>
        <Kv label="Mode">{i.mode === "live" ? (isNative(i) ? "Live — a real system of record inside FlowForge" : "Live — talks to the real service") : "Simulated — realistic adapter, no external calls"}</Kv>
        <Kv label="Status">{s.label}</Kv>
        <Kv label="Last checked">{relTime(i.last_checked_at)}</Kv>
        <Kv label="Latency">{i.latency_ms ? `${i.latency_ms} ms` : "—"}</Kv>
        <Kv label="Calls / failures">{i.calls_total} / {i.failures_total} ({failureRate(i)}%)</Kv>
      </dl>
      <div><h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Capabilities</h3><div className="flex flex-wrap gap-1">{i.capabilities.map((c) => <Badge key={c} tone="blue">{c}</Badge>)}</div></div>
      <div>
        <h3 className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500"><Settings2 className="size-3.5" aria-hidden />Setup</h3>
        {help ? (
          <>
            <p className="mb-2 text-sm text-slate-600">{i.mode === "live" ? "This integration is live. These server environment variables control it:" : "This integration is simulated until the server is configured. Set these environment variables on the API service and restart it; no change is needed here."}</p>
            <ul className="divide-y divide-slate-100 rounded-md ring-1 ring-inset ring-slate-200">
              {help.vars.map(([name, text, required]) => (
                <li key={name} className="flex flex-wrap items-start gap-x-3 gap-y-0.5 px-3 py-2"><code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">{name}</code>{required && <Badge tone="amber">switches to live</Badge>}<span className="w-full text-xs text-slate-500">{text}</span></li>
              ))}
            </ul>
          </>
        ) : <p className="text-sm text-slate-600">{isNative(i) ? "This is a FlowForge-native system of record: its data lives in your database, so there is nothing to configure. Connect or disconnect it to see how the exception engine responds." : "This integration runs on a simulated adapter behind the same interface a live API would implement. It needs no configuration here; connect or disconnect it to see how the exception engine responds."}</p>}
      </div>
      {canManage && (
        <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4">
          <Button loading={busy === `${i.key}:check`} onClick={() => onCheck(i)}>Run health check</Button>
          {s.key === "disconnected" ? <Button variant="primary" loading={busy === `${i.key}:patch`} onClick={() => onToggle(i, true)}>Reconnect</Button> : <Button variant="danger" loading={busy === `${i.key}:patch`} onClick={() => onToggle(i, false)}>Disconnect</Button>}
        </div>
      )}
    </div>
  );
}

export default function Integrations() {
  const { can } = useAuth();
  const toast = useToast();
  const state = useApi("/integrations", { interval: 8000 });
  const [q, setQ] = useState("");
  const [st, setSt] = useState("all");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [openKey, setOpenKey] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const canManage = can("integrations:manage");
  const closeDetails = useCallback(() => setOpenKey(null), []);
  const closeConfirm = useCallback(() => setConfirm(null), []);

  async function call(i, kind, body, ok) {
    setBusy(`${i.key}:${kind}`); setError(null);
    try { await api(`/integrations/${i.key}${kind === "check" ? "/check" : ""}`, { method: kind === "check" ? "POST" : "PATCH", body }); await state.reload(); toast.success(ok); }
    catch (e) { setError(e.message); toast.error(e.message); } finally { setBusy(null); }
  }
  const check = (i) => call(i, "check", undefined, `${i.name}: health check finished.`);
  const toggle = (i, connect) => (connect ? call(i, "patch", { status: "connected" }, `${i.name} reconnected.`) : setConfirm(i));

  return (
    <>
      <PageHeader title="Integrations" subtitle="Enterprise systems FlowForge acts through. ERP, accounting, CRM, HR, vendors and documents are live systems of record in your database; email, market intelligence and company data go live when their keys are set. Disconnect one to watch the exception engine respond." />
      {error && <div role="alert" className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      <Async state={state} skeletonRows={4} empty={Object.assign((d) => !d.length, { element: <Card><EmptyState title="No integrations registered" /></Card> })}>
        {(list) => {
          const shown = filterIntegrations(list, { q, state: st });
          const n = (k) => list.filter((i) => integrationState(i).key === k).length;
          const open = list.find((i) => i.key === openKey);
          return (
            <>
              <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Connected" value={n("live") + n("simulated")} tone="green" hint={`of ${list.length}`} />
                <Stat label="Live" value={n("live")} tone="blue" hint="real external service" />
                <Stat label="Degraded" value={n("degraded")} tone={n("degraded") ? "amber" : "slate"} />
                <Stat label="Disconnected" value={n("disconnected")} tone={n("disconnected") ? "red" : "slate"} />
              </div>
              <FilterBar>
                <SearchInput className="w-full sm:w-64" value={q} onChange={setQ} placeholder="Search integrations" label="Search integrations" />
                <div className="max-w-full overflow-x-auto"><Segmented label="Integration state" value={st} onChange={setSt} options={[{ key: "all", label: "All" }, { key: "live", label: "Live", count: n("live") }, { key: "simulated", label: "Simulated", count: n("simulated") }, { key: "degraded", label: "Degraded", count: n("degraded") }, { key: "disconnected", label: "Disconnected", count: n("disconnected") }]} /></div>
              </FilterBar>
              {shown.length === 0 ? <Card><EmptyState title="No integrations match" hint="Change the search or state filter." action={<Button size="sm" onClick={() => { setQ(""); setSt("all"); }}>Clear filters</Button>} /></Card> : (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{shown.map((i) => <Tile key={i.key} i={i} canManage={canManage} busy={busy} onCheck={check} onToggle={toggle} onDetails={(x) => setOpenKey(x.key)} />)}</div>
              )}
              <Modal open={Boolean(open)} onClose={closeDetails} title={open?.name || "Integration"} description="Integration details and setup" size="lg">
                {open && <Details i={open} canManage={canManage} busy={busy} onCheck={check} onToggle={toggle} />}
              </Modal>
              <ConfirmDialog open={Boolean(confirm)} onClose={closeConfirm} tone="danger" title={`Disconnect ${confirm?.name || ""}?`}
                message="Workflows that need it will raise exceptions until it is reconnected." confirmLabel="Disconnect"
                onConfirm={() => call(confirm, "patch", { status: "disconnected" }, `${confirm.name} disconnected.`)} />
            </>
          );
        }}
      </Async>
    </>
  );
}
