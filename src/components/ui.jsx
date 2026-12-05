"use client";
import { ArrowDownRight, ArrowUpRight, CircleAlert, CircleCheck, Info, Search, X } from "lucide-react";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

export const cn = (...c) => c.filter(Boolean).join(" ");

const TONES = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  blue: "bg-accent-50 text-accent-700 ring-accent-100",
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
  orange: "bg-orange-50 text-orange-700 ring-orange-200",
};

export function Badge({ tone = "slate", children, className }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset", TONES[tone], className)}>
      {children}
    </span>
  );
}

const STATUS = {
  pending: ["slate", "Pending"], running: ["blue", "Running"], completed: ["green", "Completed"], failed: ["red", "Failed"],
  waiting_human: ["amber", "Waiting for human"], resolved: ["violet", "Resolved"], skipped: ["slate", "Skipped"],
  cancelled: ["slate", "Cancelled"], auto_resolved: ["green", "Auto-resolved"], awaiting_review: ["amber", "Awaiting review"],
  escalated: ["orange", "Escalated"], resolved_by_human: ["violet", "Resolved by human"], rejected: ["slate", "Rejected"],
  retrying: ["blue", "Retrying"], resolving: ["blue", "Recovering"], open: ["amber", "Open"], approved: ["green", "Approved"],
  modified: ["violet", "Modified"], connected: ["green", "Connected"], disconnected: ["red", "Disconnected"], degraded: ["amber", "Degraded"],
};

export function StatusBadge({ status }) {
  const [tone, label] = STATUS[status] || ["slate", status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function Dot({ tone = "green", pulse }) {
  const c = { green: "bg-emerald-500", red: "bg-red-500", amber: "bg-amber-500", slate: "bg-slate-400", blue: "bg-accent-500" }[tone];
  return <span className={cn("inline-block size-2 rounded-full", c, pulse && "animate-pulse")} />;
}

export function Button({ variant = "secondary", size = "md", className, href, loading, children, ...props }) {
  const base = "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-all duration-150 active:scale-[.98] disabled:opacity-50 disabled:pointer-events-none whitespace-nowrap";
  const sizes = { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5 text-sm", lg: "h-11 px-5 text-sm" };
  const variants = {
    primary: "bg-accent-600 text-white hover:bg-accent-700 shadow-sm hover:shadow",
    secondary: "bg-white text-slate-800 ring-1 ring-inset ring-slate-300 hover:bg-slate-50",
    danger: "bg-white text-red-700 ring-1 ring-inset ring-red-200 hover:bg-red-50",
    success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
    dark: "bg-ink-900 text-white hover:bg-ink-800",
    ghost: "text-slate-600 hover:bg-slate-100",
  };
  const cls = cn(base, sizes[size], variants[variant], className);
  if (href) return <Link href={href} className={cls}>{children}</Link>;
  return (
    <button className={cls} disabled={loading || props.disabled} {...props}>
      {loading && <Spinner className="size-3.5" />}
      {children}
    </button>
  );
}

export function Spinner({ className }) {
  return <span className={cn("inline-block size-4 animate-spin rounded-full border-2 border-current border-t-transparent", className)} role="status" aria-label="Loading" />;
}

export function Card({ className, children, ...rest }) {
  return <section className={cn("min-w-0 rounded-xl border border-slate-200 bg-white shadow-[0_1px_2px_rgba(15,23,42,.04)]", className)} {...rest}>{children}</section>;
}

export function CardHeader({ title, subtitle, action, className }) {
  return (
    <div className={cn("flex items-start justify-between gap-3 border-b border-slate-100 px-4 py-3", className)}>
      <div>
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, eyebrow }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-accent-600">{eyebrow}</div>}
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Percentage change since the previous period. `good` says whether an increase is good news (it is not for failures). */
export function Delta({ pct, label, good = true }) {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return null;
  const up = pct > 0, flat = pct === 0;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  const tone = flat ? "text-slate-500" : up === good ? "text-emerald-600" : "text-red-600";
  return (
    <span className={cn("tnum inline-flex items-center gap-0.5 text-xs font-medium", tone)}>
      {!flat && <Icon aria-hidden="true" className="size-3.5" strokeWidth={2} />}
      {flat ? "0%" : `${up ? "+" : ""}${Math.round(pct)}%`}
      {label && <span className="ml-1 font-normal text-slate-500">{label}</span>}
    </span>
  );
}

export function Stat({ label, value, hint, tone = "slate", href, icon: Icon, delta }) {
  const tones = { slate: "text-slate-900", amber: "text-amber-700", red: "text-red-700", green: "text-emerald-700", blue: "text-accent-700" };
  const chips = { slate: "bg-slate-100 text-slate-500", amber: "bg-amber-50 text-amber-600", red: "bg-red-50 text-red-600", green: "bg-emerald-50 text-emerald-600", blue: "bg-accent-50 text-accent-600" };
  const body = (
    <div className={cn("h-full rounded-xl border border-slate-200 bg-white px-4 py-3.5 shadow-[0_1px_2px_rgba(15,23,42,.04)] transition-all duration-150",
      href && "hover:-translate-y-0.5 hover:border-slate-300 hover:shadow-md")}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</div>
        {Icon && <span className={cn("grid size-7 shrink-0 place-items-center rounded-lg", chips[tone])}><Icon aria-hidden="true" className="size-3.5" strokeWidth={2} /></span>}
      </div>
      <div className={cn("tnum mt-1.5 text-2xl font-semibold tracking-tight", tones[tone])}>{value}</div>
      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-slate-500">{delta && <Delta {...delta} />}{hint && <span>{hint}</span>}</div>
    </div>
  );
  return href ? <Link href={href} className="block h-full rounded-xl">{body}</Link> : body;
}

export function Skeleton({ className }) {
  return <div className={cn("ff-skeleton rounded", className)} aria-hidden />;
}

export function LoadingBlock({ rows = 4 }) {
  return (
    <div className="space-y-2 p-4" aria-busy="true">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}
    </div>
  );
}

export function ErrorState({ error, onRetry, title = "Something went wrong" }) {
  return (
    <div role="alert" className="m-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm">
      <div className="font-medium text-red-800">{title}</div>
      <p className="mt-1 text-red-700">{error?.message || "Unexpected error."}</p>
      <p className="mt-1 text-xs text-red-600/80">{error?.status === 403 ? "Your role does not have access to this area." : "Nothing was lost — you can retry safely."}</p>
      {onRetry && error?.status !== 403 && <Button size="sm" className="mt-3" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function EmptyState({ title, hint, action, icon }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="mb-3 grid size-10 place-items-center rounded-full bg-slate-100 text-slate-400">{icon || "○"}</div>
      <div className="text-sm font-medium text-slate-800">{title}</div>
      {hint && <p className="mt-1 max-w-sm text-xs text-slate-500">{hint}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

/** Renders loading / error / empty / content for an useApi() result. */
export function Async({ state, empty, skeletonRows, children }) {
  if (state.loading && !state.data) return <LoadingBlock rows={skeletonRows} />;
  if (state.error && !state.data) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (empty && empty(state.data)) return empty.element;
  return children(state.data);
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={cn("-mb-px flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors",
            value === t.key ? "border-accent-600 text-accent-700" : "border-transparent text-slate-500 hover:text-slate-800")}>
          {t.label}
          {t.count !== undefined && <span className="tnum rounded bg-slate-100 px-1.5 text-[11px] text-slate-600">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Kv({ label, children, mono }) {
  return (
    <div className="grid grid-cols-[120px_1fr] gap-2 py-1.5 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className={cn("min-w-0 break-words text-slate-900", mono && "font-mono text-xs")}>{children ?? "—"}</dd>
    </div>
  );
}

export function Json({ value, className }) {
  if (value === null || value === undefined) return <span className="text-xs text-slate-400">—</span>;
  return (
    <pre className={cn("max-h-64 overflow-auto rounded-md bg-slate-50 p-2.5 font-mono text-[11px] leading-relaxed text-slate-700 ring-1 ring-inset ring-slate-200", className)}>
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function Pager({ page, pages, total, onPage }) {
  if (!total) return null;
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
      <span className="tnum">{total} total</span>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <span className="tnum">Page {page} of {pages}</span>
        <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  );
}

export const inputCls = "h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:outline-none focus:ring-2 focus:ring-accent-100";

export function Field({ label, hint, error, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-700">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[11px] text-slate-500">{hint}</span>}
      {error && <span className="mt-1 block text-[11px] text-red-600">{error}</span>}
    </label>
  );
}

export function SearchInput({ value, onChange, placeholder = "Search…", className, label = "Search" }) {
  return (
    <div className={cn("relative", className)}>
      <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
      <input type="search" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className={cn(inputCls, "pl-8")} />
    </div>
  );
}

export function Avatar({ name = "", size = "md", className }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
  return (
    <span aria-hidden="true" className={cn("grid shrink-0 place-items-center rounded-full bg-gradient-to-br from-accent-500 to-accent-700 font-semibold text-white",
      size === "sm" ? "size-7 text-[11px]" : "size-8 text-xs", className)}>{initials}</span>
  );
}

/** Modal dialog: closes on Esc or backdrop click, locks page scroll, returns focus, and focuses its first control. */
export function Modal({ open, onClose, title, description, children, footer, size = "md" }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
      if (e.key === "Tab" && ref.current) {
        const items = [...ref.current.querySelectorAll('a[href],button:not([disabled]),input,select,textarea,[tabindex]:not([tabindex="-1"])')];
        if (!items.length) return;
        const first = items[0], last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    ref.current?.querySelector("input,select,textarea,button")?.focus();
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = overflow; previous?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div className="ff-fade absolute inset-0 bg-slate-900/50 backdrop-blur-[2px]" onClick={onClose} aria-hidden="true" />
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title}
        className={cn("ff-pop relative max-h-[90vh] w-full overflow-auto rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200", size === "lg" ? "max-w-2xl" : size === "sm" ? "max-w-sm" : "max-w-md")}>
        <div className="flex items-start justify-between gap-3 px-5 pt-5">
          <div><h2 className="text-base font-semibold text-slate-900">{title}</h2>{description && <p className="mt-1 text-sm text-slate-500">{description}</p>}</div>
          <button type="button" aria-label="Close" onClick={onClose} className="-m-1 rounded-lg p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"><X className="size-4" /></button>
        </div>
        {children && <div className="px-5 py-4 text-sm text-slate-700">{children}</div>}
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, onConfirm, onCancel, title, description, confirmLabel = "Confirm", tone = "primary", loading }) {
  return (
    <Modal open={open} onClose={onCancel} title={title} description={description} size="sm"
      footer={<><Button onClick={onCancel}>Cancel</Button><Button variant={tone === "danger" ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirmLabel}</Button></>} />
  );
}

const ToastContext = createContext(null);
const TOAST_ICON = { success: CircleCheck, error: CircleAlert, info: Info };
const TOAST_TONE = { success: "text-emerald-600", error: "text-red-600", info: "text-accent-600" };

/** Wrap the app once; call `useToast()(message, { tone, title })` anywhere below it. Without a provider it is a no-op. */
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const next = useRef(1);
  const dismiss = useCallback((id) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const push = useCallback((message, { tone = "info", title, ms = 4500 } = {}) => {
    const id = next.current++;
    setItems((xs) => [...xs.slice(-3), { id, message, tone, title }]);
    if (ms) setTimeout(() => dismiss(id), ms);
  }, [dismiss]);
  const value = useMemo(() => push, [push]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,22rem)] flex-col gap-2" role="region" aria-live="polite" aria-label="Notifications">
        {items.map((t) => {
          const Icon = TOAST_ICON[t.tone] || Info;
          return (
            <div key={t.id} className="ff-toast pointer-events-auto flex items-start gap-2.5 rounded-xl border border-slate-200 bg-white p-3 shadow-lg">
              <Icon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", TOAST_TONE[t.tone])} />
              <div className="min-w-0 flex-1 text-sm">{t.title && <div className="font-medium text-slate-900">{t.title}</div>}<div className="text-slate-600">{t.message}</div></div>
              <button type="button" aria-label="Dismiss" onClick={() => dismiss(t.id)} className="rounded p-0.5 text-slate-400 hover:text-slate-700"><X className="size-3.5" /></button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext) || (() => {});
}

/** Pill-style filter group (single choice). `options` are [value, label] pairs or { value, label, count }. */
export function Segmented({ options, value, onChange, label = "Filter" }) {
  return (
    <div role="group" aria-label={label} className="inline-flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1">
      {options.map((o) => {
        const [v, l, count] = Array.isArray(o) ? o : [o.value, o.label, o.count];
        const on = value === v;
        return (
          <button key={String(v)} type="button" aria-pressed={on} onClick={() => onChange(v)}
            className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition-all duration-150", on ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200" : "text-slate-600 hover:text-slate-900")}>
            {l}{count !== undefined && <span className="tnum ml-1.5 text-slate-400">{count}</span>}
          </button>
        );
      })}
    </div>
  );
}

const BAR = { blue: "bg-accent-500", green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500", slate: "bg-slate-400" };

export function ProgressBar({ value, tone = "blue", label, className }) {
  const pct = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  return (
    <div className={cn("h-1.5 overflow-hidden rounded-full bg-slate-200", className)} role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className={cn("h-full rounded-full transition-all duration-300", BAR[tone])} style={{ width: `${pct}%` }} />
    </div>
  );
}

/** Colour strip down the left edge of a row or card to show priority/severity at a glance. */
export const SEVERITY_BAR = { high: "border-l-4 border-l-red-500", medium: "border-l-4 border-l-amber-400", low: "border-l-4 border-l-emerald-400", info: "border-l-4 border-l-accent-500", none: "border-l-4 border-l-transparent" };

export const thCls = "px-3 py-2.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500";

/** Rounded square carrying a provider's initials: a neutral stand-in for a logo that needs no external image. */
const MARK_TONES = ["from-sky-500 to-blue-600", "from-emerald-500 to-teal-600", "from-violet-500 to-indigo-600", "from-amber-500 to-orange-600", "from-rose-500 to-pink-600", "from-cyan-500 to-sky-600", "from-lime-500 to-green-600"];
export function ProviderMark({ name = "", seed = 0, className }) {
  const letters = name.replace(/[^A-Za-z ]/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
  const tone = MARK_TONES[Math.abs([...String(seed || name)].reduce((a, c) => a + c.charCodeAt(0), 0)) % MARK_TONES.length];
  return <span aria-hidden="true" className={cn("grid size-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-sm font-bold text-white shadow-sm", tone, className)}>{letters}</span>;
}
