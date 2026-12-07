"use client";
import { useCallback, useState } from "react";
import { FlaskConical, Pencil, Power } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, EmptyState, FilterBar, PageHeader, SearchInput, Segmented, Stat, cn, inputCls } from "@/components/ui";
import { Modal, useToast } from "@/components/overlay";
import { fmtDateTime, inr, titleCase } from "@/lib/format";
import { groupPolicies } from "@/lib/ops";

const MONEY = ["amount", "max_amount", "min_amount"];

function summarize(p) {
  const x = p.params;
  if (x.categories) return x.categories.join(", ");
  if (x.max_amount !== undefined) return `≤ ${inr(x.max_amount)}`;
  if (x.min_amount !== undefined) return `≥ ${inr(x.min_amount)}`;
  if (x.amount !== undefined) return `≥ ${inr(x.amount)} → ${x.role}`;
  if (x.threshold_pct !== undefined) return `> ${x.threshold_pct}% above historical average`;
  if (x.max_quantity !== undefined) return `max ${x.max_quantity} units`;
  if (x.fields) return `requires ${x.fields.join(", ")}`;
  if (x.min !== undefined) return `minimum ${x.min}`;
  if (x.weights) return Object.entries(x.weights).map(([k, v]) => `${k} ${v}`).join(" · ");
  return "—";
}

function Editor({ p, onSaved, onCancel }) {
  const [params, setParams] = useState(p.params);
  const [severity, setSeverity] = useState(p.severity);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const setKey = (k, v) => setParams((s) => ({ ...s, [k]: v }));
  const dirty = severity !== p.severity || JSON.stringify(params) !== JSON.stringify(p.params);
  async function save() {
    setBusy(true); setError(null);
    try { await api(`/policies/${p.id}`, { method: "PATCH", body: { params, severity } }); await onSaved(); } catch (e) { setError(e.message); setBusy(false); }
  }
  return (
    <div className="space-y-5">
      <p className="text-sm text-slate-600">{p.description}</p>
      <fieldset className="space-y-3">
        <legend className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Thresholds and values</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(params).map(([k, v]) => (
            <label key={k} className={cn("block", typeof v === "object" && !Array.isArray(v) && "sm:col-span-2")}>
              <span className="mb-1 block text-xs font-medium text-slate-700">{titleCase(k)}{MONEY.includes(k) && typeof v === "number" ? ` — ${inr(v)}` : ""}</span>
              {typeof v === "number" ? <input className={inputCls} type="number" step="any" value={v} onChange={(e) => setKey(k, e.target.value === "" ? 0 : Number(e.target.value))} />
                : Array.isArray(v) ? <><input className={inputCls} value={v.join(", ")} onChange={(e) => setKey(k, e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} /><span className="mt-1 block text-[11px] text-slate-500">Comma-separated list</span></>
                : k === "role" ? <select className={inputCls} value={v} onChange={(e) => setKey(k, e.target.value)}>{["approver", "manager", "admin"].map((r) => <option key={r}>{r}</option>)}</select>
                : typeof v === "object" ? <div className="grid grid-cols-3 gap-2">{Object.entries(v).map(([wk, wv]) => <label key={wk} className="text-[11px] text-slate-500">{wk}<input className={inputCls} type="number" step="0.05" value={wv} onChange={(e) => setKey(k, { ...v, [wk]: Number(e.target.value) })} /></label>)}</div>
                : <input className={inputCls} value={v} onChange={(e) => setKey(k, e.target.value)} />}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="block">
        <span className="mb-1 block text-xs font-medium text-slate-700">Enforcement</span>
        <select className={inputCls} value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="block">Block (hard stop → human override)</option><option value="warn">Warn (flag for review)</option></select>
        <span className="mt-1 block text-[11px] text-slate-500">{severity === "block" ? "A violation stops the workflow until a person overrides it." : "A violation is flagged and routed for review but does not stop the workflow."}</span>
      </label>
      {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
      <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4"><Button variant="primary" loading={busy} disabled={!dirty} onClick={save}>Save policy</Button><Button variant="ghost" onClick={onCancel}>Cancel</Button>{!dirty && <span className="self-center text-xs text-slate-400">No changes yet</span>}</div>
    </div>
  );
}

function PolicyRow({ p, canWrite, onEdit, onToggle, busy }) {
  return (
    <li className={cn("flex flex-wrap items-start justify-between gap-3 px-4 py-3.5", !p.enabled && "bg-slate-50/60")}>
      <div className={cn("min-w-0 flex-1", !p.enabled && "opacity-70")}>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm font-semibold text-slate-900">{p.name}</span>
          <Badge tone={p.enabled ? "green" : "slate"}><span className={cn("size-1.5 rounded-full", p.enabled ? "bg-emerald-500" : "bg-slate-400")} />{p.enabled ? "Active" : "Inactive"}</Badge>
          <Badge tone={p.severity === "block" ? "red" : "amber"}>{p.severity === "block" ? "Blocks" : "Warns"}</Badge>
        </div>
        <p className="mt-0.5 text-xs text-slate-500">{p.description}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-800 ring-1 ring-inset ring-slate-200">{summarize(p)}</span>
          <span className="text-[11px] text-slate-400">v{p.version}{p.updated_by ? ` · ${p.updated_by} · ${fmtDateTime(p.updated_at)}` : ""}</span>
        </div>
      </div>
      {canWrite && (
        <div className="flex gap-1.5">
          <Button size="sm" onClick={() => onEdit(p.id)} aria-label={`Edit ${p.name}`}><Pencil className="size-3" aria-hidden />Edit</Button>
          <Button size="sm" variant="ghost" loading={busy === p.id} onClick={() => onToggle(p)} aria-label={`${p.enabled ? "Disable" : "Enable"} ${p.name}`}><Power className="size-3" aria-hidden />{p.enabled ? "Disable" : "Enable"}</Button>
        </div>
      )}
    </li>
  );
}

export default function Policies() {
  const { can } = useAuth();
  const toast = useToast();
  const state = useApi("/policies");
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [q, setQ] = useState("");
  const [st, setSt] = useState("all");
  const canWrite = can("policies:write");
  const closeEditor = useCallback(() => setEditing(null), []);

  async function toggle(p) {
    setError(null); setBusy(p.id);
    try { await api(`/policies/${p.id}`, { method: "PATCH", body: { enabled: !p.enabled } }); await state.reload(); toast.success(`${p.name} ${p.enabled ? "disabled" : "enabled"}.`); }
    catch (e) { setError(e.message); toast.error(e.message); } finally { setBusy(null); }
  }

  return (
    <>
      <PageHeader title="Policies & decision rules" subtitle="Business rules are data, not code. Changes take effect for the next workflow step that evaluates them and are recorded in the audit trail."
        actions={canWrite && <Button href="/policies/simulator"><FlaskConical className="size-4" aria-hidden />Try changes in the simulator</Button>} />
      {!canWrite && <div className="mb-3 rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-600">Read-only: only administrators can modify policies.</div>}
      {error && <div role="alert" className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      <Async state={state} skeletonRows={6} empty={Object.assign((d) => !d.length, { element: <Card><EmptyState title="No policies configured" hint="Policies are created by the seed data." /></Card> })}>
        {(list) => {
          const groups = groupPolicies(list, { q, state: st });
          const editingPolicy = list.find((p) => p.id === editing);
          const active = list.filter((p) => p.enabled).length;
          return (
            <>
              <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Policies" value={list.length} />
                <Stat label="Active" value={active} tone="green" />
                <Stat label="Inactive" value={list.length - active} tone={list.length - active ? "amber" : "slate"} />
                <Stat label="Hard blocks" value={list.filter((p) => p.enabled && p.severity === "block").length} tone="red" hint="enabled and blocking" />
              </div>
              <FilterBar>
                <SearchInput className="w-full sm:w-64" value={q} onChange={setQ} placeholder="Search policies" label="Search policies" />
                <div className="max-w-full overflow-x-auto"><Segmented label="Policy state" value={st} onChange={setSt} options={[{ key: "all", label: "All" }, { key: "active", label: "Active", count: active }, { key: "inactive", label: "Inactive", count: list.length - active }]} /></div>
              </FilterBar>
              {groups.length > 1 && (
                <nav aria-label="Policy categories" className="-mt-1 mb-4 flex gap-1.5 overflow-x-auto pb-1">
                  {groups.map((g) => <a key={g.category} href={`#policy-${g.category}`} className="shrink-0 rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-600 ring-1 ring-inset ring-slate-200 hover:bg-slate-50">{g.title} <span className="tnum text-slate-400">{g.items.length}</span></a>)}
                </nav>
              )}
              {groups.length === 0 ? <Card><EmptyState title="No policies match" hint="Change the search or state filter." action={<Button size="sm" onClick={() => { setQ(""); setSt("all"); }}>Clear filters</Button>} /></Card> : (
                <div className="space-y-4">
                  {groups.map((g) => (
                    <Card key={g.category} id={`policy-${g.category}`} className="scroll-mt-4">
                      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
                        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{g.title}</h2>
                        <span className="tnum text-xs text-slate-400">{g.items.filter((p) => p.enabled).length}/{g.items.length} active</span>
                      </div>
                      <ul className="divide-y divide-slate-100">{g.items.map((p) => <PolicyRow key={p.id} p={p} canWrite={canWrite} busy={busy} onEdit={setEditing} onToggle={toggle} />)}</ul>
                    </Card>
                  ))}
                </div>
              )}
              <Modal open={Boolean(editingPolicy)} onClose={closeEditor} title={editingPolicy ? `Edit: ${editingPolicy.name}` : "Edit policy"} description={editingPolicy ? `${titleCase(editingPolicy.category)} policy · version ${editingPolicy.version}` : undefined} size="lg">
                {editingPolicy && <Editor key={editingPolicy.id} p={editingPolicy} onCancel={closeEditor} onSaved={async () => { const n = editingPolicy.name; setEditing(null); await state.reload(); toast.success(`${n} saved.`); }} />}
              </Modal>
            </>
          );
        }}
      </Async>
    </>
  );
}
