"use client";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import { CornerDownLeft, Search, Workflow as WorkflowIcon } from "lucide-react";
import { api } from "@/lib/api";
import { filterCommands, isMac, moveActive, workflowRef } from "@/lib/commands";
import { Spinner, StatusBadge, cn } from "@/components/ui";

export function Kbd({ children, className }) {
  return <kbd className={cn("rounded border border-slate-200 bg-slate-50 px-1.5 font-sans text-[11px] font-medium text-slate-500", className)}>{children}</kbd>;
}

export const shortcutLabel = () => (isMac() ? "⌘K" : "Ctrl K");

/** Opens on Ctrl/⌘+K anywhere in the app. `commands`: [{ id, label, group, icon, keywords, href | run }]. */
export default function CommandPalette({ open, onOpenChange, commands, canSearchWorkflows }) {
  // Ctrl/⌘+K toggles from anywhere, including inside text fields (the shortcut is not a character people type).
  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); onOpenChange(!open); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);
  if (!open || typeof document === "undefined") return null;
  // Mounted only while open, so every opening starts from an empty query.
  return createPortal(<Palette onOpenChange={onOpenChange} commands={commands} canSearchWorkflows={canSearchWorkflows} />, document.body);
}

function Palette({ onOpenChange, commands, canSearchWorkflows }) {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef(null);
  const listRef = useRef(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [found, setFound] = useState({ q: "", items: [], error: null });

  // Lock page scroll and give focus back to whatever had it on close.
  useEffect(() => {
    const opener = document.activeElement;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    inputRef.current?.focus();
    return () => { document.body.style.overflow = prev; opener?.focus?.(); };
  }, []);

  // Live workflow search through the same endpoint the Workflows page uses (titles, and WF-#### references).
  const term = query.trim();
  useEffect(() => {
    if (!canSearchWorkflows || term.length < 2) return undefined;
    let alive = true;
    const t = setTimeout(async () => {
      try {
        const res = await api(`/workflows?q=${encodeURIComponent(workflowRef(term) || term)}&page_size=6`);
        if (alive) setFound({ q: term, items: res.items || [], error: null });
      } catch (e) {
        if (alive) setFound({ q: term, items: [], error: e.message });
      }
    }, 180);
    return () => { alive = false; clearTimeout(t); };
  }, [term, canSearchWorkflows]);

  const items = useMemo(() => {
    const cmds = filterCommands(commands, query);
    const wfs = term.length >= 2 && found.q === term
      ? found.items.map((w) => ({ id: `wf-${w.id}`, label: w.title, hint: w.ref, status: w.status, group: "Workflows", icon: WorkflowIcon, href: `/workflows/${w.id}` }))
      : [];
    return [...cmds, ...wfs];
  }, [commands, query, term, found]);

  const safeActive = items.length ? Math.min(active, items.length - 1) : -1;

  const run = useCallback((item) => {
    if (!item) return;
    onOpenChange(false);
    if (item.href) router.push(item.href);
    else item.run?.();
  }, [onOpenChange, router]);

  const onKeyDown = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setActive((i) => moveActive(Math.min(i, items.length - 1), e.key === "ArrowDown" ? 1 : -1, items.length)); }
    else if (e.key === "Home" && e.ctrlKey) { e.preventDefault(); setActive(0); }
    else if (e.key === "End" && e.ctrlKey) { e.preventDefault(); setActive(items.length - 1); }
    else if (e.key === "Enter") { e.preventDefault(); run(items[safeActive]); }
    else if (e.key === "Escape") { e.preventDefault(); onOpenChange(false); }
    else if (e.key === "Tab") e.preventDefault(); // the input is the only stop; arrows move through results
  };

  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${safeActive}"]`)?.scrollIntoView({ block: "nearest" });
  }, [safeActive]);

  const optionId = (i) => `${listId}-opt-${i}`;
  let lastGroup = null;
  const searching = canSearchWorkflows && term.length >= 2 && found.q !== term;

  return (
    <div className="fixed inset-0 z-[55] flex items-start justify-center p-3 pt-[12vh] sm:p-4 sm:pt-[14vh]" data-state="open">
      <div className="ff-overlay absolute inset-0 bg-ink-950/60 backdrop-blur-[2px]" onClick={() => onOpenChange(false)} aria-hidden />
      <div role="dialog" aria-modal="true" aria-label="Command palette"
        className="ff-pop relative flex max-h-[70vh] w-full max-w-xl flex-col overflow-hidden rounded-xl bg-surface shadow-2xl ring-1 ring-slate-200">
        <div className="flex items-center gap-2.5 border-b border-slate-200 px-4">
          <Search className="size-4 shrink-0 text-slate-400" aria-hidden />
          <input ref={inputRef} value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onKeyDown}
            role="combobox" aria-expanded="true" aria-controls={listId} aria-autocomplete="list"
            aria-activedescendant={safeActive >= 0 ? optionId(safeActive) : undefined}
            placeholder={canSearchWorkflows ? "Search pages, actions and workflows…" : "Search pages and actions…"}
            className="h-12 min-w-0 flex-1 bg-transparent text-[15px] text-slate-900 placeholder:text-slate-400 focus:outline-none focus-visible:outline-none" />
          {searching ? <Spinner className="size-3.5 text-slate-400" /> : <Kbd className="hidden sm:inline">Esc</Kbd>}
        </div>
        <ul ref={listRef} id={listId} role="listbox" aria-label="Results" className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-1.5">
          {items.map((item, i) => {
            const header = item.group !== lastGroup;
            lastGroup = item.group;
            const Icon = item.icon;
            return (
              <li key={item.id} role="presentation">
                {header && <div role="presentation" className="px-2.5 pb-1 pt-2.5 text-[11px] font-semibold uppercase tracking-[.1em] text-slate-400">{item.group}</div>}
                <div id={optionId(i)} role="option" aria-selected={i === safeActive} data-index={i}
                  onMouseMove={() => i !== safeActive && setActive(i)} onClick={() => run(item)}
                  className={cn("flex cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-sm", i === safeActive ? "bg-accent-50 text-slate-900" : "text-slate-700")}>
                  {Icon && <span className={cn("grid size-7 shrink-0 place-items-center rounded-md ring-1 ring-inset", i === safeActive ? "bg-surface text-accent-600 ring-accent-100" : "bg-slate-50 text-slate-500 ring-slate-200")}><Icon className="size-4" aria-hidden /></span>}
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  {item.status && <StatusBadge status={item.status} />}
                  {item.hint && <span className="tnum shrink-0 font-mono text-xs text-slate-400">{item.hint}</span>}
                  {i === safeActive && <CornerDownLeft className="size-3.5 shrink-0 text-slate-400" aria-hidden />}
                </div>
              </li>
            );
          })}
          {items.length === 0 && !searching && (
            <li className="px-3 py-10 text-center text-sm text-slate-500">
              {found.error && found.q === term ? <>Workflow search failed: {found.error}</> : <>Nothing matches “{term}”.{canSearchWorkflows && term.length < 2 ? "" : " Try a page name, an action, or a workflow reference like WF-1012."}</>}
            </li>
          )}
          {items.length === 0 && searching && <li className="px-3 py-10 text-center text-sm text-slate-500">Searching workflows…</li>}
        </ul>
        <div className="hidden items-center gap-4 border-t border-slate-200 bg-slate-50 px-4 py-2 text-xs text-slate-500 sm:flex">
          <span className="flex items-center gap-1.5"><Kbd>↑</Kbd><Kbd>↓</Kbd>move</span>
          <span className="flex items-center gap-1.5"><Kbd>Enter</Kbd>open</span>
          <span className="flex items-center gap-1.5"><Kbd>Esc</Kbd>close</span>
          <span className="ml-auto flex items-center gap-1.5"><Kbd>{shortcutLabel()}</Kbd>toggle</span>
        </div>
      </div>
    </div>
  );
}
