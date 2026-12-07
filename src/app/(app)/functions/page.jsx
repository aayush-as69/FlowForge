"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Briefcase, Building2, FileText, KeyRound, Receipt, ShoppingCart, Sparkles } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { Async, Badge, Card, EmptyState, FilterBar, PageHeader, SearchInput, Segmented, cn } from "@/components/ui";

const REUSED = ["Workflow engine", "Decision engine", "Exception engine", "Approval system", "Policy engine", "Audit system", "Integration layer", "AI orchestration"];
const ICONS = { procurement: ShoppingCart, expense_approval: Receipt, it_access: KeyRound, invoice_processing: FileText, sourcing: Building2 };

function Stat({ label, value, href }) {
  const inner = <div><div className="tnum text-xl font-semibold text-slate-900">{value}</div><div className="text-xs text-slate-500">{label}</div></div>;
  return href ? <Link href={href} className="relative z-10 -m-1 rounded-md p-1 hover:bg-slate-50">{inner}</Link> : inner;
}

function FunctionTile({ f }) {
  const active = f.status === "active";
  const Icon = ICONS[f.key] || Briefcase;
  const body = (
    <Card className={cn("group relative flex h-full flex-col p-5 transition-[transform,box-shadow,border-color]", active ? "hover:-translate-y-0.5 hover:border-accent-300 hover:shadow-md" : "bg-slate-50/60")}>
      <div className="flex items-start justify-between gap-2">
        <span className={cn("grid size-10 place-items-center rounded-lg", active ? "bg-accent-50 text-accent-600" : "bg-slate-100 text-slate-400")}><Icon className="size-5" aria-hidden /></span>
        <Badge tone={active ? "green" : "slate"}><span className={cn("size-1.5 rounded-full", active ? "bg-emerald-500" : "bg-slate-400")} />{active ? "Active" : "Coming soon"}</Badge>
      </div>
      <h2 className="mt-3 text-base font-semibold tracking-tight text-slate-900">{active ? <Link href={`/functions/${f.key}`} className="after:absolute after:inset-0 after:content-['']">{f.name}</Link> : f.name}</h2>
      <p className="mt-1 text-sm text-slate-600">{f.description}</p>
      <div className="mt-3 rounded-md bg-slate-50 px-2.5 py-1.5 font-mono text-xs text-slate-500 ring-1 ring-inset ring-slate-100">{f.outcome}</div>
      {active && f.stats && (
        <div className="mt-4 flex gap-6">
          <Stat label="active" value={f.stats.active} href={`/workflows?status=active&function=${f.key}`} />
          <Stat label="completed" value={f.stats.completed} href={`/workflows?status=completed&function=${f.key}`} />
          <Stat label="total" value={f.stats.total} href={`/workflows?function=${f.key}`} />
        </div>
      )}
      <div className="mt-auto pt-4">
        {active
          ? <span className="inline-flex items-center gap-1 text-sm font-medium text-accent-700">Open {f.name} <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden /></span>
          : <span className="text-xs text-slate-500">Planned on the same engine — no platform rebuild required.</span>}
      </div>
    </Card>
  );
  return active ? body : <div aria-disabled>{body}</div>;
}

export default function Functions() {
  const state = useApi("/functions");
  const [q, setQ] = useState("");
  const [show, setShow] = useState("all");
  return (
    <>
      <PageHeader title="Business functions" subtitle="FlowForge takes ownership of an entire function — from first input to finished outcome. Procurement and Company Sourcing are built in code; Expense Approval, IT Access and Invoice Processing are pure data on the same engines; the rest are planned." />
      <FilterBar>
        <SearchInput className="w-full sm:w-64" value={q} onChange={setQ} placeholder="Search functions" label="Search functions" />
        <div className="max-w-full overflow-x-auto"><Segmented label="Show" value={show} onChange={setShow} options={[{ key: "all", label: "All" }, { key: "active", label: "Active" }, { key: "planned", label: "Planned" }]} /></div>
      </FilterBar>
      <Async state={state} skeletonRows={5}>
        {(fns) => {
          const needle = q.trim().toLowerCase();
          const list = fns.filter((f) => (show === "all" || (show === "active") === (f.status === "active")) && (!needle || `${f.name} ${f.description}`.toLowerCase().includes(needle)));
          return list.length === 0 ? <Card><EmptyState title="No functions match" hint="Clear the search or switch the filter." /></Card> : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{list.map((f) => <FunctionTile key={f.key} f={f} />)}</div>
          );
        }}
      </Async>
      <Card className="mt-6 p-5">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><Sparkles className="size-4 text-accent-600" aria-hidden />One platform, many functions</h2>
        <p className="mt-1 text-sm text-slate-600">Procurement is an implementation of a reusable function-automation engine. A new function only declares its steps, policies and exception types; everything below is shared.</p>
        <div className="mt-3 flex flex-wrap gap-1.5">{REUSED.map((r) => <Badge key={r} tone="blue">{r}</Badge>)}</div>
      </Card>
    </>
  );
}
