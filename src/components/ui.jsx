"use client";
import Link from "next/link";
import { useState } from "react";
import { ArrowDown, ArrowUp, ChevronDown, Search, X as XIcon } from "lucide-react";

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
    <span className={cn("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset", TONES[tone], className)}>
      {children}
    </span>
  );
}

const STATUS = {
  pending: ["slate", "Pending"], running: ["blue", "Running"], completed: ["green", "Completed"], failed: ["red", "Failed"],
  waiting_human: ["amber", "Waiting for human"], waiting_external: ["blue", "Waiting for vendor or delivery"], superseded: ["slate", "Withdrawn"], resolved: ["violet", "Resolved"], skipped: ["slate", "Skipped"],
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
  const base = "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors disabled:opacity-50 disabled:pointer-events-none whitespace-nowrap";
  const sizes = { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5 text-sm", lg: "h-11 px-5 text-sm" };
  const variants = {
    primary: "bg-accent-600 text-white hover:bg-accent-700 shadow-sm dark:hover:bg-accent-500",
    secondary: "bg-surface text-slate-800 ring-1 ring-inset ring-slate-300 hover:bg-slate-50",
    danger: "bg-surface text-red-700 ring-1 ring-inset ring-red-200 hover:bg-red-50",
    success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
    dark: "bg-ink-900 text-white hover:bg-ink-800 dark:bg-white dark:text-ink-950 dark:hover:bg-slate-900",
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
  return <section className={cn("rounded-lg border border-slate-200 bg-surface shadow-[0_1px_2px_rgba(15,23,42,.04)]", className)} {...rest}>{children}</section>;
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
        {eyebrow && <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-accent-600">{eyebrow}</div>}
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, tone = "slate", href }) {
  const tones = { slate: "text-slate-900", amber: "text-amber-700", red: "text-red-700", green: "text-emerald-700", blue: "text-accent-700" };
  const body = (
    <div className="rounded-lg border border-slate-200 bg-surface px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,.04)] transition-colors hover:border-slate-300">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={cn("tnum mt-1 text-2xl font-semibold tracking-tight", tones[tone])}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  );
  return href ? <Link href={href}>{body}</Link> : body;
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
    <div role="alert" className="m-4 rounded-md border border-red-200 bg-red-50 p-4 text-sm">
      <div className="font-medium text-red-800">{title}</div>
      <p className="mt-1 text-red-700">{error?.message || "Unexpected error."}</p>
      <p className="mt-1 text-xs text-red-600/80">{error?.status === 403 ? "Your role does not have access to this area." : "Nothing was lost — you can retry safely."}</p>
      {onRetry && error?.status !== 403 && <Button size="sm" className="mt-3" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function EmptyState({ title, hint, action }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="mb-3 grid size-9 place-items-center rounded-full bg-slate-100 text-slate-400">○</div>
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
          {t.count !== undefined && <span className="tnum rounded bg-slate-100 px-1.5 text-xs text-slate-600">{t.count}</span>}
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
  if (value === null || value === undefined) return <span className="text-xs text-slate-500">—</span>;
  return (
    <pre className={cn("max-h-64 overflow-auto rounded-md bg-slate-50 p-2.5 font-mono text-xs leading-relaxed text-slate-700 ring-1 ring-inset ring-slate-200", className)}>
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

export const inputCls = "h-9 w-full rounded-md border border-slate-300 bg-surface px-2.5 text-base sm:text-sm text-slate-900 placeholder:text-slate-500 focus:border-accent-500 focus:outline-none focus:ring-2 focus:ring-accent-500/40";

export function Field({ label, hint, error, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-700">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-red-600">{error}</span>}
    </label>
  );
}

// ---------------------------------------------------------------- design-system additions (redesign)

export function SearchInput({ value, onChange, placeholder = "Search", className, label = "Search" }) {
  return (
    <div className={cn("relative", className)}>
      <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
      <input type="search" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className={cn(inputCls, "pl-8 pr-8")} />
      {value && <button type="button" aria-label="Clear search" onClick={() => onChange("")} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:text-slate-700"><XIcon className="size-3.5" /></button>}
    </div>
  );
}

export function Select({ value, onChange, options, label, className }) {
  return (
    <span className="relative inline-flex">
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn(inputCls, "w-auto cursor-pointer appearance-none pr-8", className)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <ChevronDown aria-hidden className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
    </span>
  );
}

/** Segmented control / filter chips: options [{ key, label, count? }]. */
export function Segmented({ value, onChange, options, label }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-lg bg-slate-100 p-0.5">
      {options.map((o) => (
        <button key={o.key} type="button" aria-pressed={value === o.key} onClick={() => onChange(o.key)}
          className={cn("flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors", value === o.key ? "bg-surface text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>
          {o.label}{o.count !== undefined && <span className="tnum text-xs text-slate-500">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function FilterBar({ children, className }) {
  return <div className={cn("mb-4 flex flex-wrap items-center gap-2", className)}>{children}</div>;
}

const SEVERITY = { critical: ["red", "Critical"], high: ["orange", "High"], medium: ["amber", "Medium"], low: ["slate", "Low"], info: ["blue", "Info"] };
export function SeverityBadge({ level }) {
  const [tone, label] = SEVERITY[level] || ["slate", level || "—"];
  return <Badge tone={tone}><span className={cn("size-1.5 rounded-full", { red: "bg-red-500", orange: "bg-orange-500", amber: "bg-amber-500", slate: "bg-slate-400", blue: "bg-accent-500" }[tone])} />{label}</Badge>;
}

/** Whole numbers once a change is 10 or more, one decimal below that, so "900.0%" never shows. */
const fmtDelta = (a) => (a >= 10 || Number.isInteger(a) ? String(Math.round(a)) : a.toFixed(1));

/** +12.5% / −3% change chip. `goodWhen` says which direction is good ("up" or "down"). */
export function DeltaBadge({ value, goodWhen = "up", suffix = "%", signed = false }) {
  if (value === null || value === undefined || Number.isNaN(value)) return <span className="text-xs text-slate-500">—</span>;
  const flat = Math.abs(value) < 0.05;
  const good = flat ? null : (value > 0) === (goodWhen === "up");
  const Icon = value > 0 ? ArrowUp : ArrowDown;
  return (
    <span className={cn("tnum inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-xs font-semibold", flat ? "bg-slate-100 text-slate-600" : good ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
      {!flat && <Icon className="size-3" aria-hidden />}{signed && !flat ? (value > 0 ? "+" : "−") : ""}{fmtDelta(Math.abs(value))}{suffix}
    </span>
  );
}

export function Progress({ value, tone = "blue", label }) {
  const c = { blue: "bg-accent-600", green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500" }[tone];
  const v = Math.max(0, Math.min(100, value || 0));
  return <div className="h-1.5 w-full rounded-full bg-slate-100" role="progressbar" aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100} aria-label={label}><div className={cn("h-1.5 rounded-full transition-[width] duration-300 ease-[var(--ease-out)]", c)} style={{ width: `${v}%` }} /></div>;
}

export function Avatar({ name, className }) {
  const initials = (name || "?").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full bg-accent-100 text-xs font-semibold text-accent-700", className)}>{initials}</span>;
}

/**
 * Table with optional click-to-sort headers. columns: [{ key, header, render?(row), sort?(row) → comparable, align?, className? }].
 * Wrapped in a horizontal scroller so wide tables never break the page on small screens.
 */
export function DataTable({ columns, rows, rowKey = "id", onRowClick, empty, initialSort, dense }) {
  const [sort, setSort] = useState(initialSort || null);
  const sorted = (() => {
    const col = sort && columns.find((c) => c.key === sort.key);
    if (!col?.sort) return rows;
    const dir = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => { const x = col.sort(a), y = col.sort(b); return (x > y ? 1 : x < y ? -1 : 0) * dir; });
  })();
  if (!rows.length && empty) return empty;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 bg-slate-50/70 text-xs font-semibold uppercase tracking-wide text-slate-500">
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={cn("whitespace-nowrap px-4 py-2.5", c.align === "right" && "text-right", c.className)}
                aria-sort={sort?.key === c.key ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
                {c.sort ? (
                  <button type="button" className="inline-flex items-center gap-1 uppercase hover:text-slate-800" onClick={() => setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === "asc" ? "desc" : "asc" }))}>
                    {c.header}{sort?.key === c.key && (sort.dir === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
                  </button>
                ) : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {sorted.map((r) => (
            <tr key={r[rowKey]} onClick={onRowClick ? () => onRowClick(r) : undefined} tabIndex={onRowClick ? 0 : undefined}
              onKeyDown={onRowClick ? (e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onRowClick(r); } } : undefined}
              className={cn("transition-colors", onRowClick && "cursor-pointer hover:bg-slate-50 focus-visible:bg-slate-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500")}>
              {columns.map((c) => <td key={c.key} className={cn(dense ? "px-4 py-2" : "px-4 py-3", c.align === "right" && "text-right tnum", c.className)}>{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
