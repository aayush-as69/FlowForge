"use client";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, X, CircleCheck, CircleAlert, Info } from "lucide-react";
import { Button, cn } from "@/components/ui";

/** Keeps a surface mounted for `ms` after it closes so its exit animation can play. */
function usePresence(open, ms = 120) {
  const [mounted, setMounted] = useState(open);
  if (open && !mounted) setMounted(true);
  useEffect(() => {
    if (open) return undefined;
    const t = setTimeout(() => setMounted(false), ms);
    return () => clearTimeout(t);
  }, [open, ms]);
  return open || mounted;
}

/** Modal dialog: focus moves in, Escape and the backdrop close it, Tab stays inside, focus returns to the opener. */
export function Modal({ open, onClose, title, description, children, footer, size = "md" }) {
  const ref = useRef(null);
  const titleId = useId();
  const present = usePresence(open, 140);
  useEffect(() => {
    if (!open) return undefined;
    const opener = document.activeElement;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const node = ref.current;
    const focusables = () => node?.querySelectorAll('a[href],button:not(:disabled),textarea,input:not(:disabled),select,[tabindex]:not([tabindex="-1"])') ?? [];
    (focusables()[0] || node)?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose?.(); }
      if (e.key === "Tab") {
        const f = [...focusables()];
        if (!f.length) return e.preventDefault();
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = prevOverflow; opener?.focus?.(); };
  }, [open, onClose]);
  if (!present || typeof document === "undefined") return null;
  const width = { sm: "max-w-sm", md: "max-w-lg", lg: "max-w-2xl", xl: "max-w-4xl" }[size];
  // Rendered on <body>, not in place: a transformed, filtered or animated ancestor becomes the containing block for
  // `position: fixed`, which left the dialog centred in the page's full height, far below the visible screen.
  return createPortal(
    <div className="fixed inset-0 z-50 grid place-items-center p-4" data-state={open ? "open" : "closed"}>
      <div className="ff-overlay absolute inset-0 bg-ink-950/60 backdrop-blur-[2px]" onClick={onClose} aria-hidden />
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}
        className={cn("ff-pop relative flex max-h-[90vh] w-full flex-col rounded-xl bg-surface shadow-2xl ring-1 ring-slate-200 focus:outline-none", width)}>
        <div className="flex items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 id={titleId} className="text-base font-semibold text-slate-900">{title}</h2>
            {description && <p className="mt-0.5 text-sm text-slate-500">{description}</p>}
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="-mr-1 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X className="size-4" /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3 rounded-b-xl">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

/** Confirmation dialog for anything destructive or irreversible. `onConfirm` may be async; the button shows progress. */
export function ConfirmDialog({ open, onClose, onConfirm, title, message, confirmLabel = "Confirm", tone = "primary" }) {
  const [busy, setBusy] = useState(false);
  async function go() {
    setBusy(true);
    try { await onConfirm(); onClose?.(); } finally { setBusy(false); }
  }
  return (
    <Modal open={open} onClose={busy ? undefined : onClose} title={title} size="sm"
      footer={<><Button onClick={onClose} disabled={busy}>Cancel</Button><Button variant={tone === "danger" ? "dark" : "primary"} className={tone === "danger" ? "!bg-red-600 hover:!bg-red-700" : ""} loading={busy} onClick={go}>{confirmLabel}</Button></>}>
      <p className="text-sm text-slate-600">{message}</p>
    </Modal>
  );
}

// ---------------------------------------------------------------- toasts
const ToastCtx = createContext(null);
const ICON = { success: CircleCheck, error: CircleAlert, info: Info };
const TONE = { success: "text-emerald-600", error: "text-red-600", info: "text-accent-600" };

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const dismiss = useCallback((id) => {
    setItems((l) => l.map((t) => (t.id === id ? { ...t, leaving: true } : t)));
    setTimeout(() => setItems((l) => l.filter((t) => t.id !== id)), 120);
  }, []);
  const push = useCallback((message, tone = "info", ms = 4500) => {
    const id = Math.random().toString(36).slice(2);
    setItems((l) => [...l.slice(-3), { id, message, tone }]);
    if (ms) setTimeout(() => dismiss(id), ms);
    return id;
  }, [dismiss]);
  const api = useMemo(() => ({ success: (m) => push(m, "success"), error: (m) => push(m, "error", 7000), info: (m) => push(m, "info") }), [push]);
  return (
    <ToastCtx.Provider value={api}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,360px)] flex-col gap-2" aria-live="polite">
        {items.map((t) => {
          const Icon = ICON[t.tone];
          return (
            <div key={t.id} data-state={t.leaving ? "closed" : "open"} role={t.tone === "error" ? "alert" : "status"} className="ff-toast pointer-events-auto flex items-start gap-2.5 rounded-lg bg-surface p-3 text-sm shadow-lg ring-1 ring-slate-200">
              <Icon className={cn("mt-0.5 size-4 shrink-0", TONE[t.tone])} />
              <span className="flex-1 text-slate-800">{t.message}</span>
              <button type="button" aria-label="Dismiss" onClick={() => dismiss(t.id)} className="text-slate-400 hover:text-slate-700"><X className="size-3.5" /></button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}

const NOOP = { success() {}, error() {}, info() {} };
export const useToast = () => useContext(ToastCtx) || NOOP;

// ---------------------------------------------------------------- dropdown menu + tooltip
/** items: [{ label, onClick, href, danger, disabled, icon, checked }]. `checked` (true/false) makes the item a radio choice. Closes on outside click / Escape; arrow keys move between items. */
export function Menu({ trigger, items, align = "right", label = "Menu" }) {
  const [open, setOpen] = useState(false);
  const present = usePresence(open, 100);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const key = (e) => {
      if (e.key === "Escape") setOpen(false);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const f = [...box.current.querySelectorAll('[role^=menuitem]:not([disabled])')];
        const i = f.indexOf(document.activeElement);
        f[(i + (e.key === "ArrowDown" ? 1 : -1) + f.length) % f.length]?.focus();
      }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className="relative inline-block" ref={box}>
      <button type="button" aria-haspopup="menu" aria-expanded={open} aria-label={label} onClick={() => setOpen((o) => !o)} className="rounded-md focus-visible:outline-2">{trigger}</button>
      {present && (
        <div role="menu" data-state={open ? "open" : "closed"} className={cn("ff-drop absolute z-40 mt-1 min-w-44 rounded-lg bg-surface p-1 shadow-lg ring-1 ring-slate-200", align === "right" ? "right-0 origin-top-right" : "left-0 origin-top-left")}>
          {items.map((it) => (
            <button key={it.label} role={it.checked === undefined ? "menuitem" : "menuitemradio"} aria-checked={it.checked} type="button" disabled={it.disabled}
              onClick={() => { setOpen(false); it.onClick?.(); }}
              className={cn("flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm disabled:opacity-50 hover:bg-slate-50 focus-visible:bg-slate-100 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500", it.danger ? "text-red-700" : "text-slate-700")}>
              {it.icon && <it.icon className="size-4 opacity-70" />}<span className="flex-1">{it.label}</span>{it.checked && <Check className="size-3.5 text-accent-600" aria-hidden />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Pure-CSS tooltip: shown on hover and keyboard focus of the wrapped element. */
export function Tooltip({ text, children, side = "right" }) {
  const pos = { right: "left-full top-1/2 ml-2 -translate-y-1/2", top: "bottom-full left-1/2 mb-2 -translate-x-1/2", bottom: "top-full left-1/2 mt-2 -translate-x-1/2" }[side];
  return (
    <span className="group/tt relative inline-flex">
      {children}
      <span role="tooltip" className={cn("pointer-events-none absolute z-50 hidden whitespace-nowrap rounded-md bg-ink-950 px-2 py-1 text-xs text-white shadow-lg ring-1 ring-white/10 group-hover/tt:block group-focus-within/tt:block", pos)}>{text}</span>
    </span>
  );
}
