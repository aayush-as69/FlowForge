"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Copy, GripVertical, Maximize2, Minus, Plus, Trash2, TriangleAlert } from "lucide-react";
import { cn } from "@/components/ui";
import { OUTCOMES, STEP_TYPES, describeStep } from "@/lib/builder";
import { minIndex } from "@/lib/builderEdit";
import { NODE_W, dropIndexFor, insertIndexAt, insertSlotY, layoutFlow, slotY } from "./layout";
import { PALETTE, RUN_META, TYPE_META } from "./meta";
import { centerOn, clampZoom, fitView, isVisible, minimapTransform, screenToWorld, startView, visibleRect, worldToScreen, zoomAt } from "./viewport";

const MAP = { w: 168, h: 112 };
const stop = (e) => e.stopPropagation();

function Edge({ edge, reached }) {
  return (
    <g>
      <path d={edge.path} fill="none" className={reached ? "stroke-slate-400" : "stroke-slate-300"} strokeWidth={2} strokeDasharray={reached ? undefined : "5 5"} strokeLinecap="round" />
      <path d={`M-5,${edge.end - 8} L5,${edge.end - 8} L0,${edge.end} Z`} className={reached ? "fill-slate-400" : "fill-slate-300"} />
    </g>
  );
}

function Node({ n, index, selected, focusable, problems, run, editable, drag, onDuplicate, onDelete, canDuplicate, canDelete }) {
  const meta = TYPE_META[n.step.type] || TYPE_META.notify;
  const Icon = meta.icon;
  const rm = run && RUN_META[run.state];
  const bad = problems.length > 0;
  const dragging = drag?.id === n.id;
  const tone = selected ? "border-accent-500 ring-2 ring-accent-100 shadow-md"
    : rm && run.state !== "unreached" ? `${rm.ring} shadow-sm`
    : rm ? rm.ring
    : bad ? "border-red-300 shadow-sm hover:border-red-400" : "border-slate-200 shadow-sm hover:border-slate-300 hover:shadow-md";
  const label = `Step ${index + 1}: ${n.step.name || "Untitled"}, ${STEP_TYPES[n.step.type]?.label || n.step.type}${bad ? `, ${problems.length} problem${problems.length > 1 ? "s" : ""}` : ""}${rm ? `, test result ${rm.label.toLowerCase()}` : ""}`;
  return (
    <div data-node-id={n.id} role="button" aria-pressed={selected} aria-label={label} tabIndex={focusable ? 0 : -1}
      className={cn("group absolute rounded-xl border bg-surface outline-none transition-[border-color,box-shadow] focus-visible:ring-2 focus-visible:ring-accent-500", tone,
        editable && n.step.type !== "extract" ? "cursor-grab" : "cursor-pointer", dragging && "z-30 cursor-grabbing opacity-95 shadow-2xl")}
      style={{ left: n.x, top: n.y, width: n.w, height: n.h, transform: dragging ? `translateY(${drag.dy}px)` : undefined, transition: dragging ? "none" : undefined }}>
      <span aria-hidden className="absolute -left-2.5 -top-2.5 grid size-5 place-items-center rounded-full bg-ink-800 text-xs font-semibold text-white ring-2 ring-white dark:bg-slate-600 dark:text-ink-950">{index + 1}</span>
      <div className="flex h-full items-center gap-3 px-3.5">
        <span className={cn("grid size-10 shrink-0 place-items-center rounded-lg", meta.chip)}><Icon className="size-5" strokeWidth={1.75} aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-semibold leading-tight text-slate-900">{n.step.name || "Untitled step"}</div>
          <div className="mt-0.5 truncate text-xs text-slate-500"><span className={cn("font-medium", meta.text)}>{meta.label}</span> · {describeStep(n.step)}</div>
          {(rm || bad) && (
            <div className="mt-1 flex items-center gap-1.5">
              {rm && <span className={cn("rounded px-1.5 py-px text-xs font-semibold", rm.chip)}>{rm.label}</span>}
              {bad && <span className="inline-flex items-center gap-0.5 rounded bg-red-50 px-1.5 py-px text-xs font-semibold text-red-700"><TriangleAlert className="size-3" aria-hidden />{problems.length === 1 ? "1 problem" : `${problems.length} problems`}</span>}
            </div>
          )}
        </div>
      </div>
      {editable && (
        <div onPointerDown={stop} className={cn("absolute -top-3.5 right-2 flex items-center gap-0.5 rounded-md bg-surface p-0.5 shadow ring-1 ring-slate-200 transition-opacity", selected ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100")}>
          {n.step.type !== "extract" && <span aria-hidden className="grid size-6 place-items-center text-slate-300"><GripVertical className="size-3.5" /></span>}
          {canDuplicate && <button type="button" aria-label={`Duplicate ${n.step.name}`} title="Duplicate (Ctrl+D)" onClick={onDuplicate} className="grid size-6 place-items-center rounded text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Copy className="size-3.5" /></button>}
          {canDelete && <button type="button" aria-label={`Delete ${n.step.name}`} title="Delete (Del)" onClick={onDelete} className="grid size-6 place-items-center rounded text-slate-500 hover:bg-red-50 hover:text-red-600"><Trash2 className="size-3.5" /></button>}
        </div>
      )}
    </div>
  );
}

function EdgeEnd({ n, kind, outcome }) {
  const meta = TYPE_META[kind];
  const Icon = meta.icon;
  const tone = kind === "outcome" && outcome ? { auto: "border-emerald-400 ring-2 ring-emerald-100", approval: "border-amber-400 ring-2 ring-amber-100", blocked: "border-red-400 ring-2 ring-red-100" }[outcome] : "border-slate-300";
  return (
    <div role="group" aria-label={`${meta.label}${kind === "outcome" && outcome ? `: ${OUTCOMES[outcome]}` : ""}`} className={cn("absolute flex items-center gap-3 rounded-full border bg-surface px-3 shadow-sm", tone)} style={{ left: n.x + 40, top: n.y + 6, width: n.w - 80, height: n.h - 12 }}>
      <span className={cn("grid size-8 shrink-0 place-items-center rounded-full", meta.chip)}><Icon className="size-4" aria-hidden /></span>
      <div className="min-w-0 leading-tight">
        <div className="truncate text-[12px] font-semibold text-slate-900">{kind === "outcome" && outcome ? OUTCOMES[outcome] : meta.label}</div>
        <div className="truncate text-[10.5px] text-slate-500">{kind === "trigger" ? "A person submits a request" : outcome ? "Result of the last test" : "Runs automatically, needs approval or is blocked"}</div>
      </div>
    </div>
  );
}

export default function Canvas({ steps, selectedId, onSelect, onReorder, onInsert, onDelete, onDuplicate, validation, states, outcome, editable }) {
  const layout = useMemo(() => layoutFlow(steps), [steps]);
  const ref = useRef(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [vpState, setVpState] = useState(null); // null until the user moves the view: then the initial view applies
  const [drag, setDrag] = useState(null);       // node being reordered { id, from, to, dy }
  const [palDrag, setPalDrag] = useState(null); // palette item being dragged { type, x, y, index }
  const [picker, setPicker] = useState(null);   // edge "+" menu { index, x, y }
  const [palOpen, setPalOpen] = useState(false);
  const g = useRef(null);
  const live = useRef({});
  const [firstH] = useState(layout.bounds.maxY); // the first view does not jump while the flow is edited
  const base = useMemo(() => (size.w ? startView(size, firstH) : { x: 0, y: 0, z: 1 }), [size, firstH]);
  const baseRef = useRef(base);
  const vp = vpState ?? base;
  const ready = size.w > 0 || typeof ResizeObserver === "undefined";
  const setVp = useCallback((next) => setVpState((cur) => (typeof next === "function" ? next(cur ?? baseRef.current) : next)), []);
  useEffect(() => { live.current = { vp, layout, steps, size }; baseRef.current = base; });

  // Track the canvas size and place the first view once it is known.
  useEffect(() => {
    const el = ref.current;
    const measure = () => { const r = el.getBoundingClientRect(); setSize((s) => (s.w === Math.round(r.width) && s.h === Math.round(r.height) ? s : { w: Math.round(r.width), h: Math.round(r.height) })); };
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const fit = useCallback(() => {
    const { layout: l, size: sz } = live.current;
    const v = fitView(l.bounds, sz, { pad: 48 });
    setVp(sz.w >= 640 ? { ...v, x: v.x + 44 } : v); // leave room for the palette on the left
  }, [setVp]);
  const zoomBy = useCallback((f) => setVp((v) => zoomAt(v, v.z * f, live.current.size.w / 2, live.current.size.h / 2)), [setVp]);

  // Ctrl/Cmd + wheel (and trackpad pinch) zooms around the cursor; a plain wheel pans.
  useEffect(() => {
    const el = ref.current;
    const onWheel = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) setVp((v) => zoomAt(v, v.z * Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top));
      else setVp((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [setVp]);

  // Bring the selected node into view when it is off-screen (e.g. picked from the list or just added).
  useEffect(() => {
    const { layout: l, size: s, vp: v } = live.current;
    const n = l.nodes.find((x) => x.id === selectedId);
    if (!n || !s.w) return;
    if (!isVisible(v, s, { x: n.x, y: n.y, w: n.w, h: n.h }, 12)) setVp(centerOn(v, s, n.x + n.w / 2, n.y + n.h / 2));
  }, [selectedId, setVp]);

  // ---- pointer gestures: pan the background, press / drag a node
  const onPointerDown = (e) => {
    if (e.button) return;
    const el = e.target.closest("[data-node-id]");
    const node = el && layout.nodes.find((n) => n.id === el.dataset.nodeId && n.kind === "step");
    const canDrag = editable && node && node.step.type !== "extract" && (e.pointerType !== "touch" || node.id === selectedId);
    g.current = { pointer: e.pointerId, sx: e.clientX, sy: e.clientY, vp0: vp, moved: false, mode: canDrag ? "node" : "pan", node, el };
    ref.current.setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e) => {
    const s = g.current;
    if (!s || s.pointer !== e.pointerId) return;
    const dx = e.clientX - s.sx, dy = e.clientY - s.sy;
    if (!s.moved && Math.hypot(dx, dy) < 4) return;
    s.moved = true;
    if (s.mode === "pan") setVp({ ...s.vp0, x: s.vp0.x + dx, y: s.vp0.y + dy });
    else {
      const wdy = dy / s.vp0.z;
      setDrag({ id: s.node.id, from: s.node.index, dy: wdy, to: dropIndexFor(layout, s.node.index, s.node.y + s.node.h / 2 + wdy, minIndex(steps)) });
    }
  };
  const endGesture = (e, commit) => {
    const s = g.current;
    if (!s || s.pointer !== e.pointerId) return;
    g.current = null;
    ref.current.releasePointerCapture?.(e.pointerId);
    if (!commit) { setDrag(null); return; }
    if (!s.moved) {
      setDrag(null);
      if (s.node) { onSelect(s.node.id); s.el.focus({ preventScroll: true }); }
      else { onSelect(null); ref.current.focus({ preventScroll: true }); }
    } else if (s.mode === "node") {
      const wdy = (e.clientY - s.sy) / s.vp0.z;
      const to = dropIndexFor(layout, s.node.index, s.node.y + s.node.h / 2 + wdy, minIndex(steps));
      setDrag(null);
      if (to !== s.node.index) onReorder(s.node.index, to);
    }
  };

  // ---- keyboard: arrows move between nodes, Enter selects, Esc clears, Del removes, Alt+arrows reorder
  const onKeyDown = (e) => {
    if (e.target.closest("input,textarea,select")) return;
    const focusedId = e.target.closest?.("[data-node-id]")?.dataset.nodeId || selectedId;
    const idx = steps.findIndex((s) => s.id === focusedId);
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === "Escape") { setPicker(null); onSelect(null); return; }
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && idx >= 0) {
      e.preventDefault();
      const to = idx + (e.key === "ArrowDown" ? 1 : -1);
      if (e.altKey && editable) { if (to >= minIndex(steps) && to < steps.length && steps[idx].type !== "extract") onReorder(idx, to); return; }
      if (to < 0 || to >= steps.length) return;
      onSelect(steps[to].id);
      ref.current.querySelector(`[data-node-id="${steps[to].id}"]`)?.focus({ preventScroll: true });
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && idx >= 0) { e.preventDefault(); onSelect(steps[idx].id); return; }
    if ((e.key === "Delete" || e.key === "Backspace") && editable && idx >= 0 && steps[idx].type !== "extract") { e.preventDefault(); onDelete(idx); return; }
    if (mod && e.key.toLowerCase() === "d" && editable && idx >= 0 && steps[idx].type !== "extract") { e.preventDefault(); onDuplicate(idx); return; }
    if (e.key === "+" || e.key === "=") zoomBy(1.2);
    else if (e.key === "-") zoomBy(1 / 1.2);
    else if (e.key === "0") fit();
  };

  // ---- palette: click to append, drag onto the canvas to insert at the drop position
  const startPalette = (type) => (e) => {
    if (!editable || e.button) return;
    e.stopPropagation();
    const start = { x: e.clientX, y: e.clientY };
    let moved = false;
    const where = (ev) => {
      const r = ref.current.getBoundingClientRect();
      const over = ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom;
      const { vp: v, layout: l, steps: st } = live.current;
      const wy = screenToWorld(v, ev.clientX - r.left, ev.clientY - r.top).y;
      return { over, index: Math.max(minIndex(st), insertIndexAt(l, wy)) };
    };
    const move = (ev) => {
      if (!moved && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 5) return;
      moved = true;
      const w = where(ev);
      setPalDrag({ type, x: ev.clientX, y: ev.clientY, index: w.over ? w.index : null });
    };
    const up = (ev) => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", cancel);
      setPalDrag(null);
      if (!moved) { onInsert(type, live.current.steps.length); setPalOpen(false); return; }
      const w = where(ev);
      if (w.over) { onInsert(type, w.index); setPalOpen(false); }
    };
    const cancel = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", cancel); setPalDrag(null); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", cancel);
  };
  const clickPalette = (type) => (e) => { if (e.detail === 0 && editable) { onInsert(type, steps.length); setPalOpen(false); } };

  // ---- minimap
  const view = visibleRect(vp, size);
  const mt = minimapTransform(layout.bounds, view, MAP);
  const mapPan = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    setVp((v) => centerOn(v, size, (e.clientX - r.left - mt.ox) / mt.s, (e.clientY - r.top - mt.oy) / mt.s));
  };

  const firstId = steps[0]?.id;
  const stepNodes = layout.nodes.filter((n) => n.kind === "step");
  const slot = drag && drag.to !== drag.from ? slotY(layout, drag.from, drag.to) : palDrag?.index != null ? insertSlotY(layout, palDrag.index) : null;
  const stateOf = (id) => states?.[id]?.state;
  const edgeReached = (edge) => !states || edge.to === "__outcome" || stateOf(edge.to) !== "unreached";
  const lo = minIndex(steps);

  return (
    <div ref={ref} role="group" aria-label="Workflow canvas" tabIndex={-1} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
      onPointerUp={(e) => endGesture(e, true)} onPointerCancel={(e) => endGesture(e, false)} onKeyDown={onKeyDown}
      onClick={(e) => { const id = e.target.closest?.("[data-node-id]")?.dataset.nodeId; if (id && steps.some((x) => x.id === id)) onSelect(id); }}
      className={cn("relative h-full w-full touch-none select-none overflow-hidden bg-slate-50 outline-none", !ready && "invisible")}
      style={{ backgroundImage: "radial-gradient(circle, var(--color-slate-300) 1px, transparent 1.2px)", backgroundSize: `${24 * vp.z}px ${24 * vp.z}px`, backgroundPosition: `${vp.x}px ${vp.y}px`, cursor: drag ? "grabbing" : undefined }}>
      <div className="absolute left-0 top-0 origin-top-left" style={{ transform: `translate(${vp.x}px, ${vp.y}px) scale(${vp.z})` }}>
        <svg className="pointer-events-none absolute left-0 top-0 overflow-visible" width="1" height="1" aria-hidden>
          {layout.edges.map((edge) => <Edge key={edge.id} edge={{ ...edge, end: layout.nodes.find((n) => n.id === edge.to).y }} reached={edgeReached(edge)} />)}
          {layout.branches.map((b) => {
            const st = stateOf(b.from);
            const hot = st === "flagged" || st === "blocked";
            return <path key={b.id} d={b.path} fill="none" stroke={b.tone === "red" ? "#fca5a5" : "#fcd34d"} strokeWidth={hot ? 3 : 2} strokeDasharray="4 4" strokeLinecap="round" />;
          })}
          {slot != null && <g><line x1={-NODE_W / 2 - 14} x2={NODE_W / 2 + 14} y1={slot} y2={slot} stroke="#2563eb" strokeWidth={3} strokeLinecap="round" /><circle cx={-NODE_W / 2 - 14} cy={slot} r={5} fill="#2563eb" /><circle cx={NODE_W / 2 + 14} cy={slot} r={5} fill="#2563eb" /></g>}
        </svg>

        {layout.nodes.map((n) => n.kind === "step"
          ? <Node key={n.id} n={n} index={n.index} selected={n.id === selectedId} focusable={n.id === selectedId || (!selectedId && n.id === firstId)}
              problems={validation.byStep[n.id] || []} run={states?.[n.id]} editable={editable} drag={drag}
              canDuplicate={n.step.type !== "extract"} canDelete={n.step.type !== "extract"}
              onDuplicate={() => onDuplicate(n.index)} onDelete={() => onDelete(n.index)} />
          : <EdgeEnd key={n.id} n={n} kind={n.kind} outcome={outcome} />)}

        {layout.branches.map((b) => (
          <div key={b.id} className={cn("absolute flex items-center justify-center gap-1.5 rounded-full border px-2 text-xs font-medium", b.tone === "red" ? "border-red-200 bg-red-50 text-red-700" : "border-amber-200 bg-amber-50 text-amber-800")}
            style={{ left: b.x, top: b.y, width: b.w, height: b.h }}>
            <span aria-hidden className={cn("size-1.5 rounded-full", b.tone === "red" ? "bg-red-500" : "bg-amber-500")} />If it fails: {b.label}
          </div>
        ))}

        {editable && !drag && layout.edges.filter((e) => e.insertIndex >= lo && e.insertIndex <= steps.length).map((e) => (
          <button key={e.id} type="button" aria-label={`Insert a step at position ${e.insertIndex + 1}`} onPointerDown={stop}
            onClick={() => { const s = worldToScreen(vp, 0, e.mid.y); setPicker({ index: e.insertIndex, x: s.x, y: s.y }); }}
            className="absolute grid size-[22px] place-items-center rounded-full border border-slate-300 bg-surface text-slate-500 shadow-sm transition hover:border-accent-500 hover:bg-accent-50 hover:text-accent-700"
            style={{ left: e.mid.x - 11, top: e.mid.y - 11 }}><Plus className="size-3.5" aria-hidden /></button>
        ))}
      </div>

      {picker && (
        <>
          <div className="absolute inset-0 z-10" onPointerDown={(e) => { e.stopPropagation(); setPicker(null); }} />
          <div role="menu" aria-label="Insert step" onPointerDown={stop} className="ff-drop absolute z-20 w-48 rounded-lg bg-surface p-1 shadow-lg ring-1 ring-slate-200"
            style={{ left: Math.max(8, Math.min(size.w - 200, picker.x + 20)), top: Math.max(8, Math.min(size.h - 150, picker.y - 20)) }}>
            {PALETTE.map((t) => {
              const m = TYPE_META[t]; const Icon = m.icon;
              return <button key={t} type="button" role="menuitem" onClick={() => { onInsert(t, picker.index); setPicker(null); }} className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm text-slate-700 hover:bg-slate-50"><span className={cn("grid size-6 place-items-center rounded", m.chip)}><Icon className="size-3.5" /></span>{m.label}</button>;
            })}
          </div>
        </>
      )}

      {editable && (
        <div onPointerDown={stop} className="absolute left-3 top-3 z-10">
          <button type="button" aria-expanded={palOpen} onClick={() => setPalOpen((o) => !o)} className="flex h-9 items-center gap-1.5 rounded-lg bg-surface px-3 text-sm font-medium text-slate-800 shadow-sm ring-1 ring-slate-200 hover:bg-slate-50 sm:hidden"><Plus className="size-4" />Add step</button>
          <div className={cn("w-44 rounded-xl bg-surface p-2 shadow-sm ring-1 ring-slate-200 max-sm:mt-2", palOpen ? "block" : "hidden", "sm:block")}>
            <div className="px-1.5 pb-1.5 pt-0.5 text-xs font-semibold uppercase tracking-wider text-slate-500">Add a step</div>
            {PALETTE.map((t) => {
              const m = TYPE_META[t]; const Icon = m.icon;
              return (
                <button key={t} type="button" aria-label={`Add ${m.label} step`} title="Click to add at the end, or drag onto the canvas" onPointerDown={startPalette(t)} onClick={clickPalette(t)}
                  className="flex w-full cursor-grab touch-none items-center gap-2 rounded-lg px-1.5 py-1.5 text-left text-[13px] font-medium text-slate-700 hover:bg-slate-50 active:cursor-grabbing">
                  <span className={cn("grid size-7 place-items-center rounded-md", m.chip)}><Icon className="size-4" aria-hidden /></span>{m.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div onPointerDown={stop} className="absolute bottom-3 left-3 z-10 flex items-center rounded-lg bg-surface p-0.5 shadow-sm ring-1 ring-slate-200">
        <button type="button" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.2)} disabled={vp.z <= 0.26} className="grid size-8 place-items-center rounded-md text-slate-600 hover:bg-slate-100 disabled:opacity-40"><Minus className="size-4" /></button>
        <button type="button" aria-label="Reset zoom to 100%" onClick={() => setVp((v) => zoomAt(v, 1, size.w / 2, size.h / 2))} className="tnum w-12 rounded-md text-center text-xs font-medium text-slate-700 hover:bg-slate-100">{Math.round(clampZoom(vp.z) * 100)}%</button>
        <button type="button" aria-label="Zoom in" onClick={() => zoomBy(1.2)} disabled={vp.z >= 1.99} className="grid size-8 place-items-center rounded-md text-slate-600 hover:bg-slate-100 disabled:opacity-40"><Plus className="size-4" /></button>
        <span aria-hidden className="mx-0.5 h-5 w-px bg-slate-200" />
        <button type="button" aria-label="Fit to view" title="Fit to view" onClick={fit} className="grid size-8 place-items-center rounded-md text-slate-600 hover:bg-slate-100"><Maximize2 className="size-4" /></button>
      </div>

      <p aria-hidden className="pointer-events-none absolute right-3 top-3 hidden text-xs text-slate-500 lg:block">Drag to pan · Ctrl/⌘ + scroll to zoom</p>

      <svg aria-label="Minimap" role="img" onPointerDown={(e) => { stop(e); e.currentTarget.setPointerCapture?.(e.pointerId); mapPan(e); }} onPointerMove={(e) => { if (e.buttons) { stop(e); mapPan(e); } }}
        width={MAP.w} height={MAP.h} className="absolute bottom-3 right-3 z-10 hidden cursor-pointer rounded-lg bg-surface/95 shadow-sm ring-1 ring-slate-200 sm:block">
        {layout.nodes.map((n) => (
          <rect key={n.id} x={n.x * mt.s + mt.ox} y={n.y * mt.s + mt.oy} width={Math.max(2, n.w * mt.s)} height={Math.max(2, n.h * mt.s)} rx={2}
            fill={n.kind === "step" ? (RUN_META[stateOf(n.id)]?.fill || TYPE_META[n.step.type]?.dot || "#94a3b8") : "var(--color-slate-700)"} opacity={n.kind === "step" ? 0.85 : 0.7} />
        ))}
        <rect x={view.x * mt.s + mt.ox} y={view.y * mt.s + mt.oy} width={view.w * mt.s} height={view.h * mt.s} rx={3} fill="rgba(37,99,235,.08)" stroke="#2563eb" strokeWidth={1.5} />
      </svg>

      {palDrag && (
        <div aria-hidden className="pointer-events-none fixed z-50 flex items-center gap-2 rounded-lg bg-surface px-2.5 py-1.5 text-[13px] font-medium text-slate-800 shadow-xl ring-1 ring-accent-500" style={{ left: palDrag.x + 12, top: palDrag.y + 12 }}>
          <Plus className="size-3.5 text-accent-600" />{TYPE_META[palDrag.type].label}
        </div>
      )}
      <span className="sr-only" aria-live="polite">{stepNodes.length} steps. Use the arrow keys to move between steps, Enter to select, Alt with arrow keys to reorder.</span>
    </div>
  );
}
