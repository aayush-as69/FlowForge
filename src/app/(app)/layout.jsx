"use client";
import { Blocks, Boxes, ChartNoAxesColumn, ChevronDown, CircleCheckBig, Inbox, LayoutDashboard, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Plug, Scale, ScrollText, Store, TriangleAlert, Workflow } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import AuthProvider, { useAuth } from "@/components/AuthProvider";
import { Avatar, Button, Dot, ErrorState, Spinner, ToastProvider, cn } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { availableDemoRoles, roleCanAccessPath } from "@/lib/demo-roles.mjs";

// Navigation is grouped by what people are doing: watch, run, build, review, connect. Each item keeps its original route and permission.
const NAV_GROUPS = [
  { key: "overview", label: "Overview", items: [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/action-center", label: "Action Center", icon: Inbox, badge: "action" },
  ] },
  { key: "operate", label: "Operate", items: [
    { href: "/functions", label: "Functions", icon: Boxes },
    { href: "/workflows", label: "Workflows", icon: Workflow },
    { href: "/approvals", label: "Approval Center", icon: CircleCheckBig, perm: "approvals:read", badge: "pending_review" },
    { href: "/exceptions", label: "Exceptions", icon: TriangleAlert, perm: "exceptions:read", badge: "open_exceptions" },
  ] },
  { key: "build", label: "Build", items: [
    { href: "/builder", label: "Builder", icon: Blocks },
    { href: "/policies", label: "Policies", icon: Scale },
  ] },
  { key: "insights", label: "Insights", items: [
    { href: "/analytics", label: "Analytics", icon: ChartNoAxesColumn, perm: "exceptions:read" },
    { href: "/audit", label: "Audit Trail", icon: ScrollText, perm: "audit:read" },
  ] },
  { key: "data", label: "Data & systems", items: [
    { href: "/vendors", label: "Vendors", icon: Store },
    { href: "/integrations", label: "Integrations", icon: Plug },
  ] },
];
const ALL_ITEMS = NAV_GROUPS.flatMap((g) => g.items);
const STORE_KEY = "ff.sidebar";

const isActive = (pathname, href) => pathname === href || pathname.startsWith(href + "/");

/** Per-viewer convenience only: the sidebar still works with storage blocked or empty. */
function loadPrefs() {
  try { return JSON.parse(window.localStorage.getItem(STORE_KEY) || "{}") || {}; } catch { return {}; }
}
function savePrefs(prefs) {
  try { window.localStorage.setItem(STORE_KEY, JSON.stringify(prefs)); } catch { /* storage unavailable: preference lasts for this visit */ }
}

function NavItem({ item, active, count, collapsed, onNavigate }) {
  return (
    <Link href={item.href} onClick={onNavigate} aria-current={active ? "page" : undefined} aria-label={collapsed ? item.label : undefined}
      className={cn("group/nav relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors duration-150",
        collapsed && "justify-center px-0",
        active ? "bg-white/10 font-medium text-white" : "text-slate-400 hover:bg-white/5 hover:text-slate-100")}>
      {active && <span aria-hidden="true" className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent-500" />}
      <item.icon aria-hidden="true" className="size-4 shrink-0 opacity-90" strokeWidth={1.75} />
      {!collapsed && <span className="flex-1 truncate">{item.label}</span>}
      {count > 0 && (collapsed
        ? <span aria-hidden="true" className="absolute right-1.5 top-1 size-2 rounded-full bg-forge-500 ring-2 ring-ink-900" />
        : <span className={cn("tnum rounded-md px-1.5 text-[11px] font-semibold", item.badge === "pending_review" ? "bg-forge-500 text-white" : "bg-red-500/90 text-white")}>{count}</span>)}
      {collapsed && (
        <span role="tooltip" className="pointer-events-none absolute left-full top-1/2 z-50 ml-2 -translate-y-1/2 whitespace-nowrap rounded-md bg-slate-900 px-2 py-1 text-xs font-medium text-white opacity-0 shadow-lg ring-1 ring-white/10 transition-opacity group-hover/nav:opacity-100 group-focus-visible/nav:opacity-100">
          {item.label}{count > 0 ? ` · ${count}` : ""}
        </span>
      )}
    </Link>
  );
}

function Shell({ children }) {
  const { user, loading, error, can, logout, isDemo, demoEnabled, demoRoles, switchDemoRole } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [closed, setClosed] = useState({});
  const [roleMenuOpen, setRoleMenuOpen] = useState(false);
  const [switchingRole, setSwitchingRole] = useState(false);
  const [switchError, setSwitchError] = useState(null);
  const summary = useApi(user ? "/dashboard/summary" : null, { interval: 6000 });
  const m = summary.data?.metrics;
  const switchRoles = availableDemoRoles({ enabled: demoEnabled, roles: demoRoles });

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const p = loadPrefs();
      setCollapsed(!!p.collapsed);
      setClosed(p.closed || {});
    });
    return () => { active = false; };
  }, []);
  useEffect(() => { queueMicrotask(() => setOpen(false)); }, [pathname]);

  async function switchRole(role) {
    setSwitchingRole(true);
    setRoleMenuOpen(false);
    setSwitchError(null);
    try {
      const result = await switchDemoRole(role);
      if (roleCanAccessPath(pathname, result.permissions)) router.refresh();
      else router.replace("/dashboard");
    } catch (e) {
      setSwitchError(e.message);
    } finally {
      setSwitchingRole(false);
    }
  }

  if (loading) return <div className="grid min-h-screen place-items-center text-slate-500"><Spinner className="size-6" /></div>;
  if (error) return <div className="mx-auto max-w-lg pt-24"><ErrorState error={error} title="Could not load your session" onRetry={() => window.location.reload()} /></div>;
  if (!user) return null;

  const toggleCollapsed = () => { const next = !collapsed; setCollapsed(next); savePrefs({ collapsed: next, closed }); };
  const toggleGroup = (key) => { const next = { ...closed, [key]: !closed[key] }; setClosed(next); savePrefs({ collapsed, closed: next }); };
  const countFor = (n) => (n.badge && m ? (n.badge === "action" ? (m.pending_review || 0) + (m.open_exceptions || 0) : m[n.badge]) : 0);
  const current = ALL_ITEMS.find((n) => isActive(pathname, n.href));
  // The drawer on small screens is always full width; collapsing only applies from lg up.
  const rail = collapsed && !open;

  const nav = (
    <nav className="ff-scroll flex-1 space-y-3 overflow-y-auto px-2 py-2" aria-label="Primary">
      {NAV_GROUPS.map((g) => {
        const items = g.items.filter((n) => !n.perm || can(n.perm));
        if (!items.length) return null;
        const hidden = !rail && closed[g.key] && !items.some((n) => isActive(pathname, n.href));
        return (
          <div key={g.key}>
            {rail ? <div className="mx-2 mb-1 border-t border-white/10" /> : (
              <button type="button" onClick={() => toggleGroup(g.key)} aria-expanded={!hidden}
                className="flex w-full items-center justify-between rounded-md px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[.12em] text-slate-500 transition-colors hover:text-slate-300">
                {g.label}
                <ChevronDown aria-hidden="true" className={cn("size-3 transition-transform duration-150", hidden && "-rotate-90")} />
              </button>
            )}
            {!hidden && (
              <div className="mt-0.5 space-y-0.5">
                {items.map((n) => <NavItem key={n.href} item={n} active={isActive(pathname, n.href)} count={countFor(n)} collapsed={rail} onNavigate={() => setOpen(false)} />)}
              </div>
            )}
          </div>
        );
      })}
    </nav>
  );

  return (
    <div className={cn("min-h-screen lg:grid lg:transition-[grid-template-columns] lg:duration-200", collapsed ? "lg:grid-cols-[68px_1fr]" : "lg:grid-cols-[244px_1fr]")}>
      <aside className={cn("fixed inset-y-0 left-0 z-40 flex w-[244px] flex-col bg-ink-900 transition-transform duration-200 lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
        collapsed && "lg:w-[68px]", open ? "translate-x-0" : "-translate-x-full")}>
        <div className={cn("flex items-center px-4 py-4", rail && "justify-center px-0")}>
          <Link href="/" className="flex items-center gap-2.5" aria-label="FlowForge home">
            <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-accent-500 to-forge-500 text-sm font-bold text-white shadow-lg shadow-accent-600/20">F</span>
            {!rail && <span className="text-[15px] font-semibold tracking-tight text-white">FlowForge</span>}
          </Link>
        </div>
        {nav}
        <div className="space-y-2 border-t border-white/10 p-3">
          {!rail && <div className="flex items-center gap-2 px-1 text-xs text-slate-400"><Dot tone="green" pulse /> All systems operational</div>}
          <button type="button" onClick={toggleCollapsed} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="hidden w-full items-center justify-center gap-2 rounded-lg px-2 py-1.5 text-xs text-slate-400 transition-colors hover:bg-white/5 hover:text-slate-100 lg:flex">
            {collapsed ? <PanelLeftOpen className="size-4" strokeWidth={1.75} /> : <><PanelLeftClose className="size-4" strokeWidth={1.75} /> Collapse</>}
          </button>
        </div>
      </aside>
      {open && <div className="ff-fade fixed inset-0 z-30 bg-slate-900/50 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-200 bg-white/85 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button className="rounded-lg p-1.5 text-slate-600 transition-colors hover:bg-slate-100 lg:hidden" aria-label="Open navigation" onClick={() => setOpen(true)}><Menu className="size-5" /></button>
            <div className="flex min-w-0 items-center gap-2 text-sm">
              <span className="hidden font-medium text-slate-900 sm:inline">Meridian Industries</span>
              {current && <><span className="hidden text-slate-300 sm:inline" aria-hidden="true">/</span><span className="truncate text-slate-500">{current.label}</span></>}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2.5">
              <Avatar name={user.name} />
              <div className="hidden text-left leading-tight sm:block">
                <div className="text-xs font-medium text-slate-900">{user.name}</div>
                <div className="text-[11px] capitalize text-slate-500">{user.role}</div>
              </div>
              {isDemo && <span className="rounded-full border border-accent-100 bg-accent-50 px-2 py-1 text-[10px] font-medium capitalize text-accent-700">Demo · {user.role}</span>}
              {isDemo && demoEnabled && <div className="relative">
                <button type="button" className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50"
                  aria-haspopup="menu" aria-expanded={roleMenuOpen} disabled={switchingRole}
                  onClick={() => setRoleMenuOpen((value) => !value)}>
                  {switchingRole ? "Switching…" : "Switch role"}
                  <ChevronDown aria-hidden="true" className="size-3.5" />
                </button>
                {roleMenuOpen && <div role="menu" className="absolute right-0 top-full z-30 mt-1 min-w-36 rounded-lg border border-slate-200 bg-white p-1 shadow-lg">
                  {switchRoles.map((item) => <button key={item.role} type="button" role="menuitem"
                    className="block w-full rounded-md px-2.5 py-1.5 text-left text-xs capitalize text-slate-700 hover:bg-slate-100"
                    onClick={() => switchRole(item.role)}>{item.label || item.role}</button>)}
                </div>}
              </div>}
            </div>
            <Button size="sm" variant="secondary" onClick={logout}><LogOut className="size-3.5" aria-hidden="true" /><span className="hidden sm:inline">Sign out</span><span className="sm:hidden">Out</span></Button>
          </div>
        </header>
        {switchError && <div role="alert" className="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700">{switchError}</div>}
        <main key={`${pathname}:${user.role}`} className="ff-enter mx-auto max-w-[1280px] px-4 py-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}

export default function AppLayout({ children }) {
  return <AuthProvider><ToastProvider><Shell>{children}</Shell></ToastProvider></AuthProvider>;
}
