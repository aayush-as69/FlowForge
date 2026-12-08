"use client";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Copy, FlaskConical, GitBranchPlus, Redo2, Rocket, Save, Trash2, TriangleAlert, Undo2, X } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, Field, Tabs, cn, inputCls } from "@/components/ui";
import { ConfirmDialog, Tooltip, useToast } from "@/components/overlay";
import { OUTCOMES, STEP_TYPES, newStep, problemsOf, removeStep, patchStep, statusTone } from "@/lib/builder";
import { countProblems, duplicateStep, insertStep, minIndex, reorderSteps, runStates, validateSteps } from "@/lib/builderEdit";
import { canRedo, canUndo, createHistory, push, redo, undo } from "@/components/builder/history";
import { TYPE_META } from "@/components/builder/meta";
import Canvas from "@/components/builder/Canvas";
import CaseEditor from "@/components/builder/CaseEditor";
import Problems from "@/components/builder/Problems";
import StepFields from "@/components/builder/StepFields";
import StepList from "@/components/builder/StepList";
import TestPanel from "@/components/builder/TestPanel";

// The shell's page-enter animation leaves a transform on <main>, which would trap a fixed bottom sheet inside it:
// below the lg breakpoint the sheet is portalled to <body> instead.
const DESKTOP = "(min-width: 1024px)";
const subscribeDesktop = (cb) => { const m = window.matchMedia?.(DESKTOP); m?.addEventListener?.("change", cb); return () => m?.removeEventListener?.("change", cb); };
const useDesktop = () => useSyncExternalStore(subscribeDesktop, () => window.matchMedia?.(DESKTOP).matches ?? true, () => true);

const isTyping = (t) => !!t?.closest?.("input,textarea,select,[contenteditable=true]");

function IconButton({ label, onClick, disabled, children }) {
  return (
    <Tooltip text={label} side="bottom">
      <button type="button" aria-label={label} disabled={disabled} onClick={onClick}
        className="grid size-9 place-items-center rounded-md text-slate-600 transition-colors hover:bg-slate-100 disabled:pointer-events-none disabled:opacity-40">{children}</button>
    </Tooltip>
  );
}

function Editor({ def, reload }) {
  const { can } = useAuth();
  const router = useRouter();
  const toast = useToast();
  const initial = useMemo(() => ({ name: def.name, description: def.description, steps: def.spec.steps, tests: def.test_cases }), [def]);
  const [hist, setHist] = useState(() => createHistory(initial));
  const [saved, setSaved] = useState(initial);
  const draft = hist.present;
  const dirty = draft !== saved;
  const [selectedId, setSelectedId] = useState(null);
  const [tab, setTab] = useState("test");
  const [sheet, setSheet] = useState(false);
  const [problems, setProblems] = useState(null);
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(null);
  const [notice, setNotice] = useState(null);
  const [publishOpen, setPublishOpen] = useState(false);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [text, setText] = useState("Need 20 monitors for engineering, budget 80000");
  const [run, setRun] = useState(null); // { res, steps } of the last dry run
  const [testProblems, setTestProblems] = useState(null);
  const desktop = useDesktop();
  const editable = can("policies:write") && def.status === "draft";

  const validation = useMemo(() => validateSteps(draft.steps), [draft.steps]);
  const issues = countProblems(validation);
  const fresh = run && run.steps === draft.steps;
  const states = useMemo(() => (fresh ? runStates(draft.steps, run.res.trace) : null), [fresh, draft.steps, run]);
  const selIndex = draft.steps.findIndex((s) => s.id === selectedId);
  const selected = selIndex >= 0 ? draft.steps[selIndex] : null;

  const change = useCallback((patch, key) => { setHist((h) => push(h, { ...h.present, ...patch }, { key })); setNotice(null); }, []);
  const select = useCallback((id) => { setSelectedId(id); if (id) { setTab("step"); setSheet(true); } else setSheet(false); }, []);

  // The settings panel sits beside the canvas, far above the "Steps as a list" card. Picking a step from that list used to
  // fill the panel off-screen, so Inspect looked dead. From the list, bring the panel into view and move focus to it, which
  // is also what a keyboard or screen-reader user needs. The canvas is already next to the panel, so it keeps focus.
  const panelRef = useRef(null);
  const [reveal, setReveal] = useState(0);
  const selectFromList = useCallback((id) => { select(id); setReveal((n) => n + 1); }, [select]);
  useEffect(() => {
    const panel = panelRef.current;
    if (!reveal || !panel) return;
    panel.focus({ preventScroll: true });
    const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    panel.scrollIntoView?.({ block: "nearest", behavior: calm ? "auto" : "smooth" });
  }, [reveal]);

  // ---- structural edits (the canvas and the list both call these)
  const steps = draft.steps;
  const addStep = (type, index = steps.length) => {
    const step = newStep(type, steps);
    change({ steps: insertStep(steps, Math.max(minIndex(steps), index), step) });
    select(step.id);
  };
  const reorder = (from, to) => change({ steps: reorderSteps(steps, from, Math.max(to, steps[from]?.type === "extract" ? 0 : minIndex(steps))) });
  const move = (i, dir) => reorder(i, i + dir);
  const remove = (i) => {
    const gone = steps[i];
    change({ steps: removeStep(steps, i) });
    if (gone?.id === selectedId) select(null);
    toast.info(`Removed “${gone?.name}”. Undo with Ctrl+Z.`);
  };
  const duplicate = (i) => { const d = duplicateStep(steps, i); if (!d.id) return; change({ steps: d.steps }); select(d.id); toast.success("Step duplicated."); };
  const patch = (i, p, key) => change({ steps: patchStep(steps, i, p) }, key);

  const doUndo = () => { setHist((h) => undo(h)); setNotice(null); };
  const doRedo = () => { setHist((h) => redo(h)); setNotice(null); };

  const act = async (label, fn) => {
    setBusy(label); setProblems(null); setNotice(null);
    try { await fn(); } catch (e) { const p = problemsOf(e); setProblems(p); toast.error(p[0]); } finally { setBusy(null); }
  };
  const save = () => act("save", async () => {
    const snap = draft;
    await api(`/builder/definitions/${def.id}`, { method: "PUT", body: { name: snap.name, description: snap.description, spec: { steps: snap.steps }, tests: snap.tests } });
    setSaved(snap); setNotice("Saved."); toast.success("Draft saved."); reload();
  });
  const runTests = () => act("tests", async () => {
    const r = await api(`/builder/definitions/${def.id}/tests/run`, { method: "POST" });
    setResults(r);
    (r.failed ? toast.error : toast.success)(`Tests: ${r.passed} of ${r.total} passing.`);
  });
  const publish = () => act("publish", async () => { await api(`/builder/definitions/${def.id}/publish`, { method: "POST" }); setNotice("Published."); toast.success("Published. Operators can now run this workflow."); reload(); });
  const version = () => act("version", async () => { const v = await api(`/builder/definitions/${def.id}/new-version`, { method: "POST" }); toast.success("New draft version created."); router.push(`/builder/${v.id}`); });

  const [testBusy, setTestBusy] = useState(false);
  const runTest = async () => {
    setTestBusy(true); setTestProblems(null);
    const snap = draft.steps;
    try {
      const res = await api("/builder/test", { method: "POST", body: { spec: { steps: snap }, text } });
      setRun({ res, steps: snap });
      toast.info(`Test result: ${OUTCOMES[res.outcome]}${res.role ? ` (${res.role})` : ""}`);
    } catch (e) { setRun(null); const p = problemsOf(e); setTestProblems(p); toast.error(p[0]); }
    finally { setTestBusy(false); }
  };
  const openTest = () => { setTab("test"); setSheet(true); if (text.trim()) runTest(); };

  // ---- guards and shortcuts
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const keys = { save, doUndo, doRedo };
  const live = useRef(keys);
  useEffect(() => { live.current = keys; });
  useEffect(() => {
    const onKey = (e) => {
      const mod = e.ctrlKey || e.metaKey;
      if (!mod) return;
      const k = e.key.toLowerCase();
      if (k === "s" && editable) { e.preventDefault(); if (dirty) live.current.save(); }
      else if (editable && !isTyping(e.target) && (k === "z" || k === "y")) { e.preventDefault(); if (k === "y" || e.shiftKey) live.current.doRedo(); else live.current.doUndo(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [editable, dirty]);

  const firstIssue = draft.steps.find((s) => validation.byStep[s.id]?.length);
  const stateLabel = dirty ? "Unsaved changes" : notice || "No unsaved changes";
  const meta = selected && (TYPE_META[selected.type] || TYPE_META.notify);

  const panel = (
    <aside aria-label="Settings panel" ref={panelRef} tabIndex={-1}
      className={cn(sheet ? "flex" : "hidden", "scroll-mt-20 lg:flex fixed inset-x-0 bottom-0 z-30 max-h-[58vh] flex-col rounded-t-2xl bg-surface shadow-[0_-10px_40px_rgba(15,23,42,.2)] ring-1 ring-slate-200",
        "lg:static lg:z-auto lg:h-[calc(100vh-13.5rem)] lg:max-h-none lg:min-h-[560px] lg:rounded-xl lg:shadow-[0_1px_2px_rgba(15,23,42,.04)] lg:ring-slate-200")}>
      <div className="flex items-center justify-between gap-2 px-3 pt-2 lg:hidden">
        <span aria-hidden className="mx-auto h-1 w-10 rounded-full bg-slate-300" />
        <button type="button" aria-label="Close panel" onClick={() => { setSheet(false); setSelectedId(null); }} className="absolute right-2 top-2 rounded p-1.5 text-slate-500 hover:bg-slate-100"><X className="size-4" /></button>
      </div>
      <div className="px-3 pt-1 lg:pt-2"><Tabs value={tab} onChange={setTab} tabs={[{ key: "step", label: "Step" }, { key: "test", label: "Test" }]} /></div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className={tab === "test" ? "" : "hidden"}>
          <TestPanel text={text} onText={setText} onRun={runTest} busy={testBusy} run={run} problems={testProblems} stale={run && !fresh} states={states} />
        </div>
        {tab === "test" ? null : selected ? (
          <div className="space-y-4">
            <div className="flex items-center gap-2.5">
              <span className={cn("grid size-9 place-items-center rounded-lg", meta.chip)}><meta.icon className="size-5" aria-hidden /></span>
              <div className="min-w-0 flex-1 leading-tight"><div className="text-sm font-semibold text-slate-900">{STEP_TYPES[selected.type]?.label}</div><div className="text-xs text-slate-500">Step {selIndex + 1} of {steps.length}</div></div>
              {editable && selected.type !== "extract" && (
                <>
                  <IconButton label="Duplicate step" onClick={() => duplicate(selIndex)}><Copy className="size-4" /></IconButton>
                  <IconButton label="Delete step" onClick={() => remove(selIndex)}><Trash2 className="size-4" /></IconButton>
                </>
              )}
            </div>
            {validation.byStep[selected.id]?.length > 0 && (
              <ul data-testid="step-problems" className="space-y-1 rounded-lg bg-red-50 p-2.5 text-xs text-red-800 ring-1 ring-inset ring-red-200">
                {validation.byStep[selected.id].map((p, i) => <li key={i} className="flex gap-1.5"><TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden />{p}</li>)}
              </ul>
            )}
            {states?.[selected.id]?.detail && <p className="rounded-lg bg-slate-50 p-2.5 text-xs text-slate-700 ring-1 ring-inset ring-slate-200"><b>Last test:</b> {states[selected.id].detail}</p>}
            <StepFields step={selected} disabled={!editable} onPatch={(p, key) => patch(selIndex, p, key)} />
          </div>
        ) : (
          <div className="space-y-4">
            <div><h2 className="text-sm font-semibold text-slate-900">Workflow details</h2><p className="mt-0.5 text-xs text-slate-500">Select a step on the canvas to configure it.</p></div>
            {editable
              ? <Field label="Description"><textarea className={`${inputCls} h-20 py-2`} value={draft.description} onChange={(e) => change({ description: e.target.value }, "desc")} /></Field>
              : <p className="text-sm text-slate-600">{draft.description || "No description."}</p>}
            <dl className="grid grid-cols-3 gap-2 text-center">
              {[["Steps", steps.length], ["Tests", draft.tests.length], ["Issues", issues]].map(([k, v]) => (
                <div key={k} className="rounded-lg bg-slate-50 py-2 ring-1 ring-inset ring-slate-200"><dd className={cn("tnum text-lg font-semibold", k === "Issues" && v ? "text-red-700" : "text-slate-900")}>{v}</dd><dt className="text-xs text-slate-500">{k}</dt></div>
              ))}
            </dl>
            {validation.global.length > 0 && <ul className="list-disc space-y-1 rounded-lg bg-amber-50 p-2.5 pl-6 text-xs text-amber-900 ring-1 ring-inset ring-amber-200">{validation.global.map((m, i) => <li key={i}>{m}</li>)}</ul>}
            <ul className="space-y-1 text-xs text-slate-500">
              <li>Drag a step to reorder it. Order is execution order.</li>
              <li>Drag from “Add a step”, or click a + on a connector, to insert.</li>
              <li>Del removes, Ctrl+D duplicates, Ctrl+Z / Ctrl+Shift+Z undo and redo.</li>
            </ul>
          </div>
        )}
      </div>
    </aside>
  );

  return (
    <div className="space-y-4">
      <Card className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5">
        <Link href="/builder" aria-label="Back to Workflow Builder" onClick={(e) => { if (dirty) { e.preventDefault(); setLeaveOpen(true); } }}
          className="grid size-9 place-items-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-900"><ArrowLeft className="size-4" /></Link>
        <div className="min-w-0 flex-1 basis-56">
          {editable
            ? <input aria-label="Workflow name" className="h-8 w-full rounded-md border border-transparent bg-transparent px-1.5 text-base font-semibold tracking-tight text-slate-900 hover:border-slate-200 focus:border-accent-500 focus:outline-none focus:ring-2 focus:ring-accent-100" value={draft.name} onChange={(e) => change({ name: e.target.value }, "name")} />
            : <h1 className="truncate px-1.5 text-base font-semibold tracking-tight text-slate-900">{def.name}</h1>}
          <div className="flex flex-wrap items-center gap-2 px-1.5 text-xs text-slate-500">
            <Badge tone={statusTone(def.status)}>{def.status} · v{def.version}</Badge>
            <span role="status" className={cn("inline-flex items-center gap-1", dirty ? "font-medium text-amber-700" : notice ? "text-emerald-700" : "")}>
              {dirty && <span aria-hidden className="size-1.5 rounded-full bg-amber-500" />}{stateLabel}
            </span>
            {def.status !== "draft" && <span>Published versions are read-only. Create a new version to change it.</span>}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {editable && issues > 0 && (
            <button type="button" onClick={() => (firstIssue ? select(firstIssue.id) : (setSelectedId(null), setTab("step"), setSheet(true)))}
              className="inline-flex h-7 items-center gap-1 rounded-md bg-red-50 px-2 text-xs font-medium text-red-700 ring-1 ring-inset ring-red-200 hover:bg-red-100"><TriangleAlert className="size-3.5" aria-hidden />{issues} {issues === 1 ? "issue" : "issues"}</button>
          )}
          {editable && <><IconButton label="Undo (Ctrl+Z)" disabled={!canUndo(hist)} onClick={doUndo}><Undo2 className="size-4" /></IconButton><IconButton label="Redo (Ctrl+Shift+Z)" disabled={!canRedo(hist)} onClick={doRedo}><Redo2 className="size-4" /></IconButton></>}
          {def.status !== "draft" && can("policies:write") && <Button loading={busy === "version"} onClick={version}><GitBranchPlus className="size-4" />Create new version</Button>}
          <Button loading={testBusy} onClick={openTest}><FlaskConical className="size-4" />Test</Button>
          {editable && <Button loading={busy === "save"} disabled={!dirty} onClick={save}><Save className="size-4" />Save draft</Button>}
          {editable && <Button loading={busy === "tests"} disabled={dirty} onClick={runTests}>Run tests</Button>}
          {editable && <Button variant="primary" loading={busy === "publish"} disabled={dirty} onClick={() => setPublishOpen(true)}><Rocket className="size-4" />Publish</Button>}
        </div>
      </Card>

      <Problems items={problems} />
      {results && <p role="status" className="text-sm text-slate-700">Tests: {results.passed} of {results.total} passing{results.failed ? ` · ${results.failed} failing` : ""}.</p>}
      {editable && dirty && <p className="text-xs text-slate-500">You have unsaved changes. Save before running tests or publishing.</p>}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Card className="overflow-hidden">
          <div className="h-[64vh] min-h-[440px] lg:h-[calc(100vh-13.5rem)] lg:min-h-[560px]">
            <Canvas steps={steps} selectedId={selected?.id || null} onSelect={select} onReorder={reorder} onInsert={addStep} onDelete={remove} onDuplicate={duplicate}
              validation={validation} states={states} outcome={fresh ? run.res.outcome : null} editable={editable} />
          </div>
        </Card>
        {desktop ? panel : createPortal(panel, document.body)}
      </div>

      <StepList steps={steps} selectedId={selected?.id || null} validation={validation} states={states} editable={editable}
        onSelect={selectFromList} onPatch={patch} onMove={move} onRemove={remove} onDuplicate={duplicate} onAdd={addStep} />
      <CaseEditor cases={draft.tests} results={results} disabled={!editable} onChange={(tests, key) => change({ tests }, key)} />

      <ConfirmDialog open={publishOpen} onClose={() => setPublishOpen(false)} title="Publish this version?" confirmLabel="Publish version"
        message="Published versions are read-only and can be started by operators. Every test case must pass. To change it later you create a new version." onConfirm={publish} />
      <ConfirmDialog open={leaveOpen} onClose={() => setLeaveOpen(false)} title="Discard unsaved changes?" confirmLabel="Discard and leave" tone="danger"
        message="Your edits to this draft have not been saved. If you leave now they are lost." onConfirm={() => router.push("/builder")} />
    </div>
  );
}

export default function BuilderEditor() {
  const { id } = useParams();
  const state = useApi(`/builder/definitions/${id}`);
  return <Async state={state}>{(def) => <Editor key={`${def.id}-${def.status}-${def.published_at}`} def={def} reload={state.reload} />}</Async>;
}
