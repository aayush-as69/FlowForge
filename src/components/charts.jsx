"use client";
import { useId, useState } from "react";
import { cn } from "@/components/ui";

// Dependency-free SVG charts. All take plain arrays, render an accessible summary, and show a hover/focus tooltip.
const PALETTE = ["#2563eb", "#16a34a", "#f59e0b", "#dc2626", "#7c3aed", "#0891b2"];

function scale(values, pad = 0.1) {
  const max = Math.max(1, ...values.filter((v) => Number.isFinite(v)));
  return max * (1 + pad);
}

export function Sparkline({ values, color = "#2563eb", className, label }) {
  const v = values?.length ? values : [0];
  const max = Math.max(1, ...v), w = 100, h = 28;
  const pts = v.map((x, i) => [v.length === 1 ? w / 2 : (i / (v.length - 1)) * w, h - 2 - (x / max) * (h - 4)]);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className={cn("h-7 w-full", className)} role="img" aria-label={label || "Trend"}>
      <polyline fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" points={pts.map((p) => p.join(",")).join(" ")} />
    </svg>
  );
}

/** series: [{ name, values, color? }]; labels: x labels (same length). area=true fills under the first series. */
export function AreaChart({ labels, series, height = 200, area = true, format = (n) => n, label }) {
  const [hover, setHover] = useState(null);
  const id = useId();
  const W = 600, H = height, L = 34, R = 20, T = 10, B = 22;
  const n = labels.length;
  const top = scale(series.flatMap((s) => s.values));
  const x = (i) => L + (n <= 1 ? (W - L - R) / 2 : (i / (n - 1)) * (W - L - R));
  const y = (v) => T + (1 - v / top) * (H - T - B);
  const ticks = [0, 0.5, 1].map((t) => Math.round(top * t));
  const every = Math.max(1, Math.ceil(n / 7));
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label || "Line chart"}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const px = ((e.clientX - r.left) / r.width) * W; setHover(Math.max(0, Math.min(n - 1, Math.round(((px - L) / (W - L - R)) * (n - 1))))); }}>
        <defs>{series.map((s, k) => <linearGradient key={k} id={`${id}-${k}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={s.color || PALETTE[k]} stopOpacity=".22" /><stop offset="1" stopColor={s.color || PALETTE[k]} stopOpacity="0" /></linearGradient>)}</defs>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="stroke-slate-200" strokeDasharray="3 3" /><text x={L - 6} y={y(t) + 3} textAnchor="end" fontSize="10" className="fill-slate-400">{t}</text></g>)}
        {labels.map((l, i) => i % every === 0 && <text key={i} x={x(i)} y={H - 6} textAnchor="middle" fontSize="10" className="fill-slate-400">{l}</text>)}
        {series.map((s, k) => {
          const c = s.color || PALETTE[k];
          const pts = s.values.map((v, i) => `${x(i)},${y(v)}`);
          return (
            <g key={s.name}>
              {area && k === 0 && n > 1 && <polygon points={`${x(0)},${y(0)} ${pts.join(" ")} ${x(n - 1)},${y(0)}`} fill={`url(#${id}-${k})`} />}
              <polyline fill="none" stroke={c} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" points={pts.join(" ")} />
              {hover !== null && <circle cx={x(hover)} cy={y(s.values[hover])} r="3.5" fill="#fff" stroke={c} strokeWidth="2" />}
            </g>
          );
        })}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} className="stroke-slate-300" />}
      </svg>
      {hover !== null && (
        <div className="pointer-events-none absolute top-1 rounded-md bg-ink-950 px-2 py-1 text-xs text-white shadow-lg ring-1 ring-white/10" style={{ left: `${(x(hover) / W) * 100}%`, transform: `translateX(${hover > n / 2 ? "-105%" : "5%"})` }}>
          <div className="font-medium">{labels[hover]}</div>
          {series.map((s, k) => <div key={s.name} className="flex items-center gap-1.5"><span className="size-1.5 rounded-full" style={{ background: s.color || PALETTE[k] }} />{s.name}: <b className="tnum">{format(s.values[hover])}</b></div>)}
        </div>
      )}
      {series.length > 1 && <div className="mt-1 flex flex-wrap gap-3 px-1 text-xs text-slate-500">{series.map((s, k) => <span key={s.name} className="flex items-center gap-1"><span className="size-2 rounded-full" style={{ background: s.color || PALETTE[k] }} />{s.name}</span>)}</div>}
    </div>
  );
}

/** Vertical bars. data: [{ label, value, color? }]. */
export function BarChart({ data, height = 180, color = "#2563eb", format = (n) => n, label }) {
  const [hover, setHover] = useState(null);
  const top = scale(data.map((d) => d.value), 0.05);
  return (
    <div className="relative" role="img" aria-label={label || "Bar chart"}>
      <div className="flex items-end gap-1" style={{ height }}>
        {data.map((d, i) => (
          <div key={d.label + i} className="group flex h-full flex-1 items-end" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <div className="w-full rounded-t transition-opacity" style={{ height: `${Math.max(2, (d.value / top) * 100)}%`, background: d.color || color, opacity: hover === null || hover === i ? 1 : 0.45 }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-1 text-xs text-slate-500">{data.map((d, i) => <span key={i} className="flex-1 truncate text-center">{data.length > 12 && i % 3 ? "" : d.label}</span>)}</div>
      {hover !== null && <div className="pointer-events-none absolute -top-1 left-1/2 -translate-x-1/2 rounded-md bg-ink-950 px-2 py-1 text-xs text-white shadow-lg ring-1 ring-white/10">{data[hover].label}: <b className="tnum">{format(data[hover].value)}</b></div>}
    </div>
  );
}

/** Donut with a centre total and a legend. data: [{ label, value, color? }]. */
export function Donut({ data, size = 140, centre, label }) {
  const total = data.reduce((a, d) => a + d.value, 0);
  const r = 52, c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className="flex flex-wrap items-center gap-5">
      <svg viewBox="0 0 140 140" width={size} height={size} role="img" aria-label={label || "Distribution"}>
        <circle cx="70" cy="70" r={r} fill="none" className="stroke-slate-100" strokeWidth="16" />
        {total > 0 && data.map((d, i) => {
          const len = (d.value / total) * c;
          const el = <circle key={d.label} cx="70" cy="70" r={r} fill="none" stroke={d.color || PALETTE[i % PALETTE.length]} strokeWidth="16" strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-acc} transform="rotate(-90 70 70)" />;
          acc += len;
          return el;
        })}
        <text x="70" y="68" textAnchor="middle" fontSize="22" fontWeight="600" className="fill-slate-900">{centre ?? total}</text>
        <text x="70" y="84" textAnchor="middle" fontSize="10" className="fill-slate-500">total</text>
      </svg>
      <ul className="space-y-1.5 text-sm">
        {data.map((d, i) => <li key={d.label} className="flex items-center gap-2"><span className="size-2.5 rounded-sm" style={{ background: d.color || PALETTE[i % PALETTE.length] }} /><span className="text-slate-600">{d.label}</span><span className="tnum ml-auto pl-3 font-medium text-slate-900">{d.value}</span></li>)}
      </ul>
    </div>
  );
}
