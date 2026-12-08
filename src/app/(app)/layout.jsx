"use client";
import { Blocks, Boxes, Building2, ChartNoAxesColumn, ChevronDown, ChevronsLeft, ChevronsRight, CircleCheckBig, FilePlus2, FlaskConical, Inbox, LayoutDashboard, LogOut, Menu as MenuIcon, PanelLeft, Plug, Scale, ScrollText, Search, Store, TriangleAlert, Workflow, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import AuthProvider, { useAuth } from "@/components/AuthProvider";
import { Avatar, Dot, ErrorState, Spinner, cn } from "@/components/ui";
import { Menu, ToastProvider, Tooltip } from "@/components/overlay";
import { useApi } from "@/lib/hooks";
import { availableDemoRoles, roleCanAccessPath } from "@/lib/demo-roles.mjs";
import CommandPalette, { Kbd, shortcutLabel } from "@/components/CommandPalette";
import ThemeToggle, { THEME_OPTIONS } from "@/components/ThemeToggle";
import { setPreference } from "@/lib/theme";

const GROUPS = [
  { key: "workspace", label: "Workspace", items: [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/action-center", label: "Action Center", icon: Inbox, badge: "action" },
  ] },
  { key: "automation", label: "Automation", items: [
    { href: "/functions", label: "Functions", icon: Boxes },
    { href: "/workflows", label: "Workflows", icon: Workflow },
    { href: "/builder", label: "Builder", icon: Blocks },
  ] },
  { key: "review", label: "Review", items: [
    { href: "/approvals", label: "Approval Center", icon: CircleCheckBig, perm: "approvals:read", badge: "pending_review" },
    { href: "/exceptions", label: "Exceptions", icon: TriangleAlert, perm: "exceptions:read", badge: "open_exceptions" },
  ] },
  { key: "insights", label: "Insights", items: [
    { href: "/analytics", label: "Analytics", icon: ChartNoAxesColumn, perm: "exceptions:read" },
    { href: "/audit", label: "Audit Trail", icon: ScrollText, perm: "audit:read" },
  ] },
  { key: "setup", label: "Setup", items: [
    { href: "/vendors", label: "Vendors", icon: Store },
    { href: "/integrations", label: "Integrations", icon: Plug },
    { href: "/policies", label: "Policies", icon: Scale },
  ] },
];
const ALL = GROUPS.flatMap((g) => g.items);

function store(key, value) {
  try { if (value === undefined) return JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ }
  return null;
}

function Logo({ collapsed }) {
  return (
    <Link href="/" className={cn("flex items-center gap-2.5 px-4 py-4", collapsed && "justify-center px-0")} aria-label="FlowForge home">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/flowforge-mark.svg" alt="" width={32} height={32} className="size-8 shrink-0 rounded-lg shadow-lg shadow-accent-600/20" />
      {!collapsed && <span className="text-[15px] font-semibold tracking-tight text-white">FlowForge</span>}
    </Link>
  );
}

function Shell({ children }) {
  const { user, loading, error, can, logout, isDemo, demoEnabled, demoRoles, switchDemoRole, orgName } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [switchError, setSwitchError] = useState(null);
  const [switching, setSwitching] = useState(false);
  const [open, setOpen] = useState(false);
  // Read once, lazily. The shell only renders after the session loads (a spinner shows until then), so this never affects hydration.
  const [collapsed, setCollapsed] = useState(() => typeof window !== "undefined" && !!store("ff.nav.collapsed"));
  const [closed, setClosed] = useState(() => (typeof window !== "undefined" && store("ff.nav.closed")) || {});
  const [palette, setPalette] = useState(false);
  const summary = useApi(user ? "/dashboard/summary" : null, { interval: 6000 });
  const m = summary.data?.metrics;
  const systems = summary.data?.integrations || [];
  const unhealthy = systems.filter((i) => i.status !== "connected").length;

  const toggleCollapsed = () => setCollapsed((c) => { store("ff.nav.collapsed", !c); return !c; });
  const toggleGroup = (k) => setClosed((c) => { const n = { ...c, [k]: !c[k] }; store("ff.nav.closed", n); return n; });

  // Only real destinations and actions, filtered by the same permissions the sidebar and the API use.
  const commands = useMemo(() => {
    if (!user) return [];
    const pages = GROUPS.flatMap((g) => g.items.filter((n) => !n.perm || can(n.perm)).map((n) => ({ id: n.href, label: n.label, group: "Go to", icon: n.icon, href: n.href, keywords: [g.label] })));
    const actions = [
      can("requests:create") && { id: "new-request", label: "New procurement request", icon: FilePlus2, href: "/functions/procurement", keywords: ["purchase", "buy", "create"] },
      can("workflows:operate") && { id: "sourcing", label: "Find companies with Crustdata", icon: Building2, href: "/functions/sourcing", keywords: ["sourcing", "startups", "search"] },
      can("policies:write") && { id: "simulate", label: "Simulate a policy change", icon: FlaskConical, href: "/policies/simulator", keywords: ["what if", "replay"] },
      { id: "sidebar", label: collapsed ? "Expand sidebar" : "Collapse sidebar", icon: PanelLeft, run: () => toggleCollapsed(), keywords: ["navigation"] },
      ...THEME_OPTIONS.map((o) => ({ id: `theme-${o.key}`, label: `Theme: ${o.label}`, icon: o.icon, run: () => setPreference(o.key), keywords: ["appearance", "dark mode", "light mode"] })),
      { id: "sign-out", label: "Sign out", icon: LogOut, run: () => logout(), keywords: ["log out"] },
    ].filter(Boolean).map((a) => ({ ...a, group: "Actions" }));
    return [...pages, ...actions];
  }, [user, can, collapsed, logout]);

  const switchRoles = availableDemoRoles({ enabled: demoEnabled, roles: demoRoles });
  async function switchRole(role) {
    setSwitching(true);
    setSwitchError(null);
    try {
      const result = await switchDemoRole(role);
      if (roleCanAccessPath(pathname, result.permissions)) router.refresh();
      else router.replace("/dashboard");
    } catch (e) {
      setSwitchError(e.message);
    } finally {
      setSwitching(false);
    }
  }

  if (loading) return <div className="grid min-h-screen place-items-center text-slate-500"><Spinner className="size-6" /></div>;
  if (error) return <div className="mx-auto max-w-lg pt-24"><ErrorState error={error} title="Could not load your session" onRetry={() => window.location.reload()} /></div>;
  if (!user) return null;

  const isActive = (href) => pathname === href || pathname.startsWith(href + "/");
  const current = ALL.find((n) => isActive(n.href));
  const mini = collapsed && !open; // the mobile drawer is always full width

  const nav = (
    <nav className="ff-sidebar-nav min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain px-2 py-2" aria-label="Primary">
      {GROUPS.map((g) => {
        const items = g.items.filter((n) => !n.perm || can(n.perm));
        if (!items.length) return null;
        const hidden = !mini && closed[g.key] && !items.some((n) => isActive(n.href));
        return (
          <div key={g.key}>
            {!mini ? (
              <button type="button" onClick={() => toggleGroup(g.key)} aria-expanded={!hidden}
                className="flex w-full items-center justify-between px-2.5 pb-1 text-xs font-semibold uppercase tracking-[.12em] text-slate-500 hover:text-slate-300">
                {g.label}<ChevronDown className={cn("size-3 transition-transform", hidden && "-rotate-90")} aria-hidden />
              </button>
            ) : <div className="mx-3 mb-1 border-t border-white/10" />}
            {!hidden && (
              <ul className="space-y-0.5">
                {items.map((n) => {
                  const active = isActive(n.href);
                  const count = n.badge && m ? (n.badge === "action" ? (m.pending_review || 0) + (m.open_exceptions || 0) : m[n.badge]) : 0;
                  const link = (
                    <Link href={n.href} onClick={() => setOpen(false)} aria-current={active ? "page" : undefined} aria-label={mini ? n.label : undefined}
                      className={cn("group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors", mini && "justify-center px-0",
                        active ? "bg-white/10 font-medium text-white" : "text-slate-400 hover:bg-white/5 hover:text-slate-100")}>
                      {active && <span aria-hidden className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent-500" />}
                      <n.icon aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.75} />
                      {!mini && <span className="flex-1">{n.label}</span>}
                      {count > 0 && (mini
                        ? <span aria-hidden className={cn("absolute right-2 top-1.5 size-2 rounded-full", n.badge === "pending_review" ? "bg-forge-500" : "bg-red-500")} />
                        : <span className={cn("tnum rounded-full px-1.5 text-xs font-semibold", n.badge === "pending_review" ? "bg-forge-500 text-white" : "bg-red-500/90 text-white")}>{count}</span>)}
                    </Link>
                  );
                  return <li key={n.href}>{mini ? <Tooltip text={count ? `${n.label} (${count})` : n.label}>{link}</Tooltip> : link}</li>;
                })}
              </ul>
            )}
          </div>
        );
      })}
    </nav>
  );

  return (
    <div className={cn("min-h-screen lg:grid", collapsed ? "lg:grid-cols-[64px_1fr]" : "lg:grid-cols-[236px_1fr]")} style={{ transition: "grid-template-columns .2s ease" }}>
      <aside className={cn("fixed inset-y-0 left-0 z-40 ff-dark-panel flex w-[236px] flex-col border-r border-white/5 bg-ink-900 transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0", collapsed && "lg:w-16", open ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex items-center justify-between">
          <Logo collapsed={mini} />
          <button type="button" className="mr-3 rounded p-1 text-slate-400 hover:bg-white/10 lg:hidden" aria-label="Close navigation" onClick={() => setOpen(false)}><X className="size-4" /></button>
        </div>
        {nav}
        <div className="border-t border-white/10 p-2">
          {summary.data && <div className={cn("flex items-center gap-2 px-2 py-1.5 text-xs text-slate-400", mini && "justify-center px-0")} title={unhealthy ? `${unhealthy} of ${systems.length} systems need attention` : "All systems operational"}><Dot tone={unhealthy ? "amber" : "green"} pulse={!unhealthy} />{!mini && (unhealthy ? `${unhealthy} of ${systems.length} systems need attention` : "All systems operational")}</div>}
          <button type="button" onClick={toggleCollapsed} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className={cn("mt-1 hidden w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs text-slate-400 hover:bg-white/5 hover:text-slate-100 lg:flex", collapsed && "justify-center px-0")}>
            {collapsed ? <ChevronsRight className="size-4" /> : <><ChevronsLeft className="size-4" />Collapse</>}
          </button>
        </div>
      </aside>
      {open && <div className="ff-overlay fixed inset-0 z-30 bg-ink-950/60 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-200 bg-surface/85 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button type="button" className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden" aria-label="Open navigation" onClick={() => setOpen(true)}><MenuIcon className="size-5" /></button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
              {orgName && <span className="hidden text-slate-500 sm:inline">{orgName}</span>}
              {current && <>{orgName && <span className="hidden text-slate-300 sm:inline">/</span>}<span className="truncate font-medium text-slate-900">{current.label}</span></>}
            </nav>
          </div>
          <div className="flex items-center gap-1.5 sm:gap-2">
          <button type="button" onClick={() => setPalette(true)} aria-label={`Search and commands (${shortcutLabel()})`} aria-keyshortcuts="Control+K Meta+K"
            className="flex h-8 items-center gap-2 whitespace-nowrap rounded-lg border border-slate-200 bg-slate-50 px-2 text-sm text-slate-500 transition-colors hover:border-slate-300 hover:text-slate-700 md:w-56 md:px-2.5">
            <Search className="size-4 shrink-0" aria-hidden /><span className="hidden min-w-0 flex-1 truncate text-left md:inline">Search or jump to…</span><Kbd className="hidden md:inline">{shortcutLabel()}</Kbd>
          </button>
          <ThemeToggle />
          {isDemo && <span className="hidden rounded-full border border-accent-100 bg-accent-50 px-2 py-1 text-xs font-medium capitalize text-accent-700 sm:inline">Demo · {user.role}</span>}
          {isDemo && demoEnabled && switchRoles.length > 0 && (
            <Menu label="Switch role" trigger={<span className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50">{switching ? "Switching…" : "Switch role"}<ChevronDown className="size-3.5" aria-hidden /></span>}
              items={switchRoles.map((r) => ({ label: r.label || r.role, onClick: () => switchRole(r.role), disabled: switching }))} />
          )}
          <Menu label="Account menu" trigger={
            <span className="flex items-center gap-2.5 rounded-lg px-1.5 py-1 hover:bg-slate-100">
              <Avatar name={user.name} />
              <span className="hidden text-left leading-tight sm:block"><span className="block text-xs font-medium text-slate-900">{user.name}</span><span className="block text-xs capitalize text-slate-500">{user.role}</span></span>
              <ChevronDown className="size-3.5 text-slate-400" aria-hidden />
            </span>}
            items={[{ label: "Sign out", icon: LogOut, onClick: logout }]} />
          </div>
        </header>
        {switchError && <div role="alert" className="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700">{switchError}</div>}
        <CommandPalette open={palette} onOpenChange={setPalette} commands={commands} canSearchWorkflows={can("workflows:read")} />
        <main key={`${pathname}:${user.role}`} className="ff-enter mx-auto max-w-[1320px] px-4 py-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}

export default function AppLayout({ children }) {
  return <AuthProvider><ToastProvider><Shell>{children}</Shell></ToastProvider></AuthProvider>;
}
