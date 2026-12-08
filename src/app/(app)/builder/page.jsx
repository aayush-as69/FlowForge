"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FlaskConical, ListChecks, Play, Plus, Workflow } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, EmptyState, Field, FilterBar, PageHeader, SearchInput, Segmented, cn, inputCls } from "@/components/ui";
import { Modal } from "@/components/overlay";
import { problemsOf, statusTone } from "@/lib/builder";

function RunBox({ def }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async () => {
    setBusy(true); setError(null);
    try { const wf = await api(`/builder/definitions/${def.id}/run`, { method: "POST", body: { text } }); router.push(`/workflows/${wf.id}`); }
    catch (e) { setError(problemsOf(e)[0]); setBusy(false); }
  };
  return (
    <div className="mt-3 space-y-2 rounded-lg bg-slate-50 p-3 ring-1 ring-inset ring-slate-200">
      <label className="block text-xs font-medium text-slate-600" htmlFor={`run-${def.id}`}>Request text</label>
      <textarea id={`run-${def.id}`} className={`${inputCls} h-20 py-2`} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Team offsite catering for 40 people, budget 48000" />
      {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
      <Button variant="primary" size="sm" loading={busy} disabled={!text.trim()} onClick={run}>Start workflow</Button>
    </div>
  );
}

function NewWorkflow({ open, onClose, templates, initialTemplate }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [template, setTemplate] = useState(initialTemplate || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const picked = (templates || []).find((t) => t.key === template);
  const create = async () => {
    if (name.trim().length < 2 || busy) return;
    setBusy(true); setError(null);
    try {
      const body = { name: name.trim(), ...(template ? { template_key: template } : {}) };
      const d = await api("/builder/definitions", { method: "POST", body });
      router.push(`/builder/${d.id}`);
    } catch (e) { setError(problemsOf(e)[0]); setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="New workflow" description="Start blank or from a template. You can change everything afterwards."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={name.trim().length < 2} onClick={create}>Create draft</Button></>}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create(); }}>
        <Field label="Name"><input autoFocus className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Travel expense approval" /></Field>
        <Field label="Start from">
          <select className={inputCls} value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option value="">Blank workflow</option>
            {(templates || []).map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
          </select>
        </Field>
        <p className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600 ring-1 ring-inset ring-slate-200">
          {picked ? <><b className="text-slate-800">{picked.name}.</b> {picked.description} Comes with {picked.steps} steps and {picked.tests} test cases.</> : "Begins with one “Understand request” step. Add policy checks, approvals and notifications on the canvas."}
        </p>
        {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
      </form>
    </Modal>
  );
}

// Template keys use hyphens and names are singular; definitions use underscores and plurals.
const norm = (x) => String(x || "").toLowerCase().replace(/[^a-z0-9]/g, "").replace(/s$/, "");

function WorkflowCard({ w, admin, canRun, running, onRun }) {
  return (
    <li className="flex flex-col rounded-xl border border-slate-200 bg-surface p-4 shadow-[0_1px_2px_rgba(15,23,42,.04)] transition-shadow hover:shadow-md">
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent-50 text-accent-700"><Workflow className="size-4.5" aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <Link href={`/builder/${w.id}`} className="block truncate font-semibold text-slate-900 hover:text-accent-700">{w.name}</Link>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone={statusTone(w.status)}>{w.status} · v{w.version}</Badge>
            <Badge tone="slate" className="font-mono">{w.key}</Badge>
          </div>
        </div>
      </div>
      <p className="mt-3 line-clamp-3 min-h-[3.75rem] text-sm text-slate-600">{w.description || "No description."}</p>
      <div className="mt-3 flex items-center gap-4 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1"><ListChecks className="size-3.5" aria-hidden />{w.steps} steps</span>
        <span className="inline-flex items-center gap-1"><FlaskConical className="size-3.5" aria-hidden />{w.tests} tests</span>
      </div>
      {w.versions.length > 1 && <p className="mt-2 text-xs text-slate-500">Versions: {w.versions.map((v) => `v${v.version} ${v.status}`).join(" · ")}</p>}
      {running && <RunBox def={w} />}
      <div className="mt-auto flex gap-2 pt-4">
        {w.runnable && canRun && <Button size="sm" variant="secondary" onClick={onRun}><Play className="size-3.5" />Run</Button>}
        <Button size="sm" variant={admin ? "primary" : "secondary"} href={`/builder/${w.id}`}>{admin ? "Open" : "View"}</Button>
      </div>
    </li>
  );
}

const STATUSES = ["published", "draft", "archived"];

export default function BuilderHome() {
  const { can } = useAuth();
  const defs = useApi("/builder/definitions");
  const templates = useApi("/builder/templates");
  const [running, setRunning] = useState(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [creating, setCreating] = useState(null); // null | { template }
  const admin = can("policies:write");

  const items = defs.data?.items;
  const counts = useMemo(() => Object.fromEntries(STATUSES.map((s) => [s, (items || []).filter((w) => w.status === s).length])), [items]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items || []).filter((w) => (status === "all" || w.status === status) && (!q || `${w.name} ${w.key} ${w.description || ""}`.toLowerCase().includes(q)));
  }, [items, query, status]);

  return (
    <>
      <PageHeader title="Workflow Builder" subtitle="Compose governed workflows from audited building blocks: understand, check policy, ask a person, notify. Every version is tested before it can be published."
        actions={admin && <Button variant="primary" onClick={() => setCreating({ template: "" })}><Plus className="size-4" />New workflow</Button>} />
      {admin && creating && <NewWorkflow open onClose={() => setCreating(null)} templates={templates.data} initialTemplate={creating.template} />}

      <FilterBar>
        <SearchInput className="w-full sm:w-72" label="Search workflows" placeholder="Search workflows" value={query} onChange={setQuery} />
        <Segmented label="Filter by status" value={status} onChange={setStatus}
          options={[{ key: "all", label: "All", count: items?.length }, ...STATUSES.map((s) => ({ key: s, label: s[0].toUpperCase() + s.slice(1), count: counts[s] }))]} />
      </FilterBar>

      <section aria-label="Your workflows" className="mb-8">
        <Async state={defs} empty={Object.assign((d) => !d.items.length, { element: <Card><EmptyState title="No workflows yet" hint={admin ? "Create one, starting from a template if you like." : "An administrator can create workflows."} action={admin && <Button variant="primary" size="sm" onClick={() => setCreating({ template: "" })}><Plus className="size-3.5" />New workflow</Button>} /></Card> })}>
          {() => shown.length ? (
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {shown.map((w) => <WorkflowCard key={w.key} w={w} admin={admin} canRun={can("workflows:operate")} running={running === w.id} onRun={() => setRunning(running === w.id ? null : w.id)} />)}
            </ul>
          ) : (
            <Card><EmptyState title="No workflows match" hint="Try a different search or status." action={<Button size="sm" onClick={() => { setQuery(""); setStatus("all"); }}>Clear filters</Button>} /></Card>
          )}
        </Async>
      </section>

      <section aria-label="Templates">
        <h2 className="text-sm font-semibold text-slate-900">Templates</h2>
        <p className="mb-3 mt-0.5 text-xs text-slate-500">Each template comes with its own test cases.</p>
        <Async state={templates}>
          {(list) => (
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {list.map((t) => {
                const inUse = (items || []).some((w) => norm(w.key) === norm(t.key) || norm(w.name) === norm(t.name));
                return (
                <li key={t.key} className={cn("flex flex-col rounded-xl border border-dashed border-slate-300 bg-surface/60 p-4")}>
                  <div className="flex items-center justify-between gap-2 font-medium text-slate-900">{t.name}{inUse && <Badge tone="slate">Already in your workflows</Badge>}</div>
                  <p className="mt-0.5 text-sm text-slate-600">{t.description}</p>
                  <div className="mt-2 flex items-center justify-between gap-2 text-xs text-slate-500">
                    <span>{t.steps} steps · {t.tests} test cases</span>
                    {admin && <Button size="sm" onClick={() => setCreating({ template: t.key })}>Use template</Button>}
                  </div>
                </li>
                );
              })}
            </ul>
          )}
        </Async>
      </section>
    </>
  );
}
