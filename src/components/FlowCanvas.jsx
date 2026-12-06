"use client";
import { Bell, FileSearch, Flag, Maximize2, Play, Scale, UserCheck, ZoomIn, ZoomOut } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { cn } from "@/components/ui";
import { STEP_TYPES, describeStep } from "@/lib/builder";

// A workflow is a sequence, so the canvas lays steps out left to right in execution order. Dragging a node past its neighbours
// reorders the workflow; panning and zooming only change the view. No dependency: plain pointer events and one CSS transform.
const NODE_W = 212, NODE_H = 104, GAP = 56, END_W = 96, PAD = 40, ROW_H = 220, EDGE_Y = ROW_H / 2;
const MIN_Z = 0.4, MAX_Z = 1.6, MAP_W = 168, MAP_H = 56;

const KIND = {
  extract: { icon: FileSearch, bar: "bg-accent-500", chip: "bg-accent-50 text-accent-700" },
  rule: { icon: Scale, bar: "bg-amber-500", chip: "bg-amber-50 text-amber-700" },
  approval: { icon: UserCheck, bar: "bg-violet-500", chip: "bg-violet-50 text-violet-700" },
  notify: { icon: Bell, bar: "bg-emerald-500", chip: "bg-emerald-50 text-emerald-700" },
};
const OUTCOME_RING = { pass: "ring-emerald-400", flag: "ring-amber-400", block: "ring-red-400" };

/** Where every node sits for a given step list. Pure, so it is easy to test. */
export function layoutNodes(steps) {
  const nodes = [{ id: "__start", kind: "start", x: PAD, y: EDGE_Y - 22, w: END_W, h: 44 }];
  let x = PAD + END_W + GAP;
  steps.forEach((s, i) => { nodes.push({ id: s.id, kind: "step", index: i, step: s, x, y: EDGE_Y - NODE_H / 2, w: NODE_W, h: NODE_H }); x += NODE_W + GAP; });
  nodes.push({ id: "__end", kind: "end", x, y: EDGE_Y - 22, w: END_W, h: 44 });
  return { nodes, width: x + END_W + PAD, height: ROW_H };
}

/** The index a dragged step should take, from where its centre was dropped relative to the other steps' centres. */
export function dropIndex(steps, fromIndex, centreX) {
  const { nodes } = layoutNodes(steps);
  const others = nodes.filter((n) => n.kind === "step" && n.index !== fromIndex);
  return others.filter((n) => n.x + n.w / 2 < centreX).length;
}

export const outcomeOf = (result = "") => (/block/i.test(result) ? "block" : /flag|approval|needs/i.test(result) ? "flag" : "pass");

function Edge({ a, b }) {
  const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2, mid = (x1 + x2) / 2;
  return (
    <g>
      <path d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`} fill="none" stroke="#94a3b8" strokeWidth="2" strokeLinecap="round" />
      <path d={`M${x2 - 7},${y2 - 5} L${x2},${y2} L${x2 - 7},${y2 + 5}`} fill="none" stroke="#94a3b8" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </g>
  );
}

export default function FlowCanvas({ steps, selectedId, onSelect, onReorder, outcomes = {}, readOnly = false, className }) {
  const vp = useRef(null);
  const gesture = useRef(null);
  const [view, setView] = useState({ x: 0, y: 0, z: 1 });
  const [drag, setDrag] = useState(null); // { id, dx, dy } in content units while a node is being moved
  const [isPanning, setIsPanning] = useState(false);
  const [viewportSize, setViewportSize] = useState({ w: 720, h: 340 });
  const { nodes, width, height } = layoutNodes(steps);
  const size = useCallback(() => ({ w: vp.current?.clientWidth || 720, h: vp.current?.clientHeight || 340 }), []);

  const fit = useCallback(() => {
    const { w, h } = size();
    const z = Math.min(1, Math.max(MIN_Z, w / width), h / height);
    setView({ z, x: (w - width * z) / 2, y: (h - height * z) / 2 });
  }, [size, width, height]);
  useEffect(() => {
    const el = vp.current;
    if (!el) return undefined;
    const updateSize = () => {
      const next = size();
      setViewportSize((current) => current.w === next.w && current.h === next.h ? current : next);
      fit();
    };
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(updateSize);
    observer?.observe(el);
    const timer = setTimeout(updateSize, 0);
    return () => { clearTimeout(timer); observer?.disconnect(); };
  }, [fit, size]);

  const zoomBy = useCallback((factor, cx, cy) => {
    setView((v) => {
      const { w, h } = size();
      const px = cx ?? w / 2, py = cy ?? h / 2;
      const z = Math.min(MAX_Z, Math.max(MIN_Z, v.z * factor));
      return { z, x: px - ((px - v.x) / v.z) * z, y: py - ((py - v.y) / v.z) * z };
    });
  }, [size]);

  // Ctrl/Cmd + wheel zooms around the cursor. A plain wheel keeps scrolling the page, so the canvas never traps it.
  useEffect(() => {
    const el = vp.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomBy(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  const capture = (e) => { try { e.currentTarget.setPointerCapture?.(e.pointerId); } catch { /* not supported: moves still arrive while over the canvas */ } };

  const onBackgroundDown = (e) => {
    if (e.target.closest?.("[data-node]") || e.target.closest?.("[data-ui]")) return;
    capture(e);
    gesture.current = { type: "pan", sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y };
    setIsPanning(true);
  };
  const onNodeDown = (e, n) => {
    e.stopPropagation();
    if (n.kind !== "step") return;
    capture(e);
    gesture.current = { type: "node", id: n.id, node: n, sx: e.clientX, sy: e.clientY, moved: false };
  };
  const onMove = (e) => {
    const g = gesture.current;
    if (!g) return;
    const dx = e.clientX - g.sx, dy = e.clientY - g.sy;
    if (g.type === "pan") setView((v) => ({ ...v, x: g.ox + dx, y: g.oy + dy }));
    else if (!readOnly && (g.moved || Math.hypot(dx, dy) > 4)) { g.moved = true; setDrag({ id: g.id, dx: dx / view.z, dy: 0 }); }
  };
  const onUp = () => {
    const g = gesture.current;
    gesture.current = null;
    setIsPanning(false);
    if (!g || g.type !== "node") return;
    if (!g.moved) { onSelect?.(g.id); setDrag(null); return; }
    const centre = g.node.x + (drag?.dx || 0) + g.node.w / 2;
    const to = dropIndex(steps, g.node.index, centre);
    setDrag(null);
    if (to !== g.node.index) onReorder?.(g.node.index, to);
    onSelect?.(g.id);
  };

  const shifted = (n) => (drag && drag.id === n.id ? { ...n, x: n.x + drag.dx } : n);
  const placed = nodes.map(shifted);

  // Minimap: the whole workflow in miniature with the visible window outlined; click it to recentre the view.
  const mapScale = Math.min(MAP_W / width, MAP_H / height);
  const { w: vw, h: vh } = viewportSize;
  const recentre = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const cx = (e.clientX - r.left) / mapScale, cy = (e.clientY - r.top) / mapScale;
    setView((v) => ({ ...v, x: vw / 2 - cx * v.z, y: vh / 2 - cy * v.z }));
  };

  return (
    <div className={cn("relative overflow-hidden rounded-xl border border-slate-200 bg-slate-50", className)}>
      <div ref={vp} role="application" aria-label="Workflow canvas. Drag a step sideways to reorder it; drag the background to pan." data-testid="flow-canvas"
        className={cn("relative h-[340px] touch-none select-none", isPanning ? "cursor-grabbing" : "cursor-grab")}
        style={{ backgroundImage: "radial-gradient(#cbd5e1 1px, transparent 1px)", backgroundSize: `${20 * view.z}px ${20 * view.z}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
        onPointerDown={onBackgroundDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}>
        <div className="absolute left-0 top-0 origin-top-left" style={{ width, height, transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})` }}>
          <svg className="pointer-events-none absolute inset-0" width={width} height={height} aria-hidden="true">
            {placed.slice(0, -1).map((n, i) => <Edge key={n.id} a={n} b={placed[i + 1]} />)}
          </svg>
          {placed.map((n) => {
            const base = { left: n.x, top: n.y, width: n.w, height: n.h };
            if (n.kind !== "step") {
              const start = n.kind === "start";
              const Icon = start ? Play : Flag;
              return (
                <div key={n.id} data-node style={base} className="absolute grid place-items-center rounded-full border border-slate-300 bg-white text-xs font-semibold text-slate-600 shadow-sm">
                  <span className="flex items-center gap-1.5"><Icon aria-hidden="true" className="size-3.5" />{start ? "Request" : "Done"}</span>
                </div>
              );
            }
            const kind = KIND[n.step.type] || KIND.rule;
            const Icon = kind.icon;
            const selected = n.id === selectedId, moving = drag?.id === n.id, oc = outcomes[n.id];
            return (
              <div key={n.id} data-node role="button" tabIndex={0} aria-pressed={selected} aria-label={`Step ${n.index + 1}: ${n.step.name}`} style={{ ...base, transition: moving ? "none" : "left .2s ease" }}
                onPointerDown={(e) => onNodeDown(e, n)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(n.id); } }}
                className={cn("absolute overflow-hidden rounded-xl bg-white text-left shadow-sm ring-1 ring-slate-200 outline-none transition-shadow",
                  !readOnly && "cursor-grab active:cursor-grabbing", moving && "z-10 shadow-xl", selected && "ring-2 ring-accent-500", oc && !selected && `ring-2 ${OUTCOME_RING[oc]}`, "focus-visible:ring-2 focus-visible:ring-accent-500")}>
                <span aria-hidden="true" className={cn("absolute inset-y-0 left-0 w-1", kind.bar)} />
                <div className="flex h-full flex-col gap-1.5 py-2.5 pl-4 pr-3">
                  <div className="flex items-center gap-2">
                    <span className={cn("grid size-6 shrink-0 place-items-center rounded-md", kind.chip)}><Icon aria-hidden="true" className="size-3.5" /></span>
                    <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{STEP_TYPES[n.step.type]?.label || n.step.type}</span>
                    <span className="tnum ml-auto text-[10px] text-slate-400">{n.index + 1}</span>
                  </div>
                  <div className="truncate text-sm font-semibold text-slate-900">{n.step.name}</div>
                  <div className="line-clamp-2 text-[11px] leading-snug text-slate-500">{describeStep(n.step)}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div data-ui className="absolute right-3 top-3 flex items-center gap-1 rounded-lg bg-white p-1 shadow ring-1 ring-slate-200">
        <button type="button" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.2)} className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100"><ZoomOut className="size-4" /></button>
        <span className="tnum w-10 text-center text-[11px] text-slate-500" aria-live="polite">{Math.round(view.z * 100)}%</span>
        <button type="button" aria-label="Zoom in" onClick={() => zoomBy(1.2)} className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100"><ZoomIn className="size-4" /></button>
        <button type="button" aria-label="Fit workflow to view" onClick={fit} className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100"><Maximize2 className="size-4" /></button>
      </div>

      <div data-ui className="absolute bottom-3 right-3 hidden overflow-hidden rounded-lg bg-white/95 shadow ring-1 ring-slate-200 sm:block" style={{ width: MAP_W, height: MAP_H }} onPointerDown={recentre} aria-hidden="true">
        <svg width={MAP_W} height={MAP_H}>
          {nodes.map((n) => <rect key={n.id} x={n.x * mapScale} y={n.y * mapScale} width={n.w * mapScale} height={n.h * mapScale} rx="2" fill={n.id === selectedId ? "#2563eb" : "#cbd5e1"} />)}
          <rect x={(-view.x / view.z) * mapScale} y={(-view.y / view.z) * mapScale} width={(vw / view.z) * mapScale} height={(vh / view.z) * mapScale} fill="rgba(37,99,235,.08)" stroke="#2563eb" strokeWidth="1" />
        </svg>
      </div>
    </div>
  );
}
