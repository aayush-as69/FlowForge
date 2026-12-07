import Link from "next/link";
import WorkflowPreview from "@/components/WorkflowPreview";
import ThemeToggle from "@/components/ThemeToggle";

const FUNCTIONS = ["Procurement", "Company Sourcing", "Expense Approval", "IT Access", "Invoice Processing"];

function Brand({ dark }) {
  return (
    <Link href="/" className="flex items-center gap-2">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/flowforge-mark.svg" alt="" width={32} height={32} className="size-8 rounded-md" />
      <span className={`text-lg font-semibold ${dark ? "text-white" : "text-slate-900"}`}>FlowForge</span>
    </Link>
  );
}

// Shared frame for sign-in, forgot-password and reset-password: brand panel with the workflow preview on wide screens,
// a compact brand header on phones, and the form always in the same place.
export default function AuthShell({ children }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(440px,36%)]">
      <aside className="ff-dark-panel relative hidden overflow-hidden bg-ink-950 p-10 text-white lg:flex">
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-30" style={{ backgroundImage: "linear-gradient(rgba(148,163,184,.1) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,.1) 1px, transparent 1px)", backgroundSize: "44px 44px", maskImage: "radial-gradient(ellipse at 30% 40%, #000 20%, transparent 75%)", WebkitMaskImage: "radial-gradient(ellipse at 30% 40%, #000 20%, transparent 75%)" }} />
        <div aria-hidden className="ff-glow pointer-events-none absolute -left-24 top-1/4 size-[420px] rounded-full bg-accent-500/30 blur-3xl" />
        <div aria-hidden className="ff-glow pointer-events-none absolute -bottom-32 right-0 size-[360px] rounded-full bg-forge-500/20 blur-3xl" style={{ animationDelay: "-4s" }} />
        <div className="relative mx-auto flex w-full max-w-xl flex-col justify-between gap-10">
        <div><Brand dark /></div>
        <div>
          <p className="text-3xl font-semibold leading-[1.1] tracking-tight text-white xl:text-4xl">Automate the function.<br /><span className="bg-gradient-to-r from-accent-100 via-slate-300 to-forge-500 bg-clip-text text-transparent">Not just the task.</span></p>
          <p className="mt-3 text-sm leading-relaxed text-slate-400">One engine runs a business function from the first input to a verified outcome. People step in only where judgment is needed, and every decision is kept in a tamper-evident audit trail.</p>
          <WorkflowPreview className="mt-7" />
          <p className="mt-5 text-xs text-slate-500">{FUNCTIONS.join(" · ")}</p>
        </div>
        <p className="text-xs text-slate-500">AI handles execution. Humans handle judgment.</p>
        </div>
      </aside>
      <main className="flex flex-col px-5 py-6 sm:px-8">
        <div className="flex items-center justify-between"><div className="lg:invisible"><Brand /></div><ThemeToggle /></div>
        <div className="flex flex-1 items-center justify-center py-8">
          <div className="w-full max-w-sm">{children}</div>
        </div>
        <div className="ff-dark-panel rounded-xl bg-ink-950 p-4 ring-1 ring-white/5 lg:hidden">
          <p className="mb-3 text-sm font-medium text-white">Automate the function. <span className="text-slate-400">Not just the task.</span></p>
          <WorkflowPreview />
        </div>
      </main>
    </div>
  );
}
