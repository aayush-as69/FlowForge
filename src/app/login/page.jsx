"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { safeNext } from "@/lib/safe-redirect.mjs";
import { Button, Field, inputCls } from "@/components/ui";

const ROLES = [
  { email: "admin@flowforge.demo", label: "Admin", hint: "Everything, incl. policy edits" },
  { email: "manager@flowforge.demo", label: "Manager", hint: "Approve Level 2 · manager sign-off" },
  { email: "approver@flowforge.demo", label: "Approver", hint: "Review exceptions" },
  { email: "requester@flowforge.demo", label: "Requester", hint: "Submit & track requests" },
  { email: "auditor@flowforge.demo", label: "Auditor", hint: "Read-only audit access" },
];

const FUNCTIONS = [
  { name: "Procurement", line: "A plain-language request becomes an approved purchase order." },
  { name: "Expense Approval", line: "Small expenses are recorded automatically; larger ones go to a manager." },
  { name: "IT Access", line: "Read-only access is granted at once; privileged access goes to an admin." },
  { name: "Invoice Processing", line: "Amounts are checked against the limit before anything is posted." },
];
const STEPS = ["Input", "Understand", "Plan", "Decide", "Execute", "Verify", "Resolve", "Outcome"];

// Demo shortcuts exist only when the build opts in (NEXT_PUBLIC_DEMO_LOGIN=1); production builds show a plain form.
const SHOW_DEMO = process.env.NEXT_PUBLIC_DEMO_LOGIN === "1";

function LoginForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [email, setEmail] = useState(SHOW_DEMO ? "admin@flowforge.demo" : "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/login", { method: "POST", body: { email, password } });
      router.replace(next);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_480px]">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-ink-950 p-10 text-white lg:flex">
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-[.35]" style={{ backgroundImage: "linear-gradient(rgba(148,163,184,.12) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,.12) 1px, transparent 1px)", backgroundSize: "44px 44px", maskImage: "radial-gradient(ellipse at 30% 40%, #000 20%, transparent 75%)", WebkitMaskImage: "radial-gradient(ellipse at 30% 40%, #000 20%, transparent 75%)" }} />
        <div aria-hidden className="ff-glow pointer-events-none absolute -left-24 top-1/4 size-[420px] rounded-full bg-accent-500/30 blur-3xl" />
        <div aria-hidden className="ff-glow pointer-events-none absolute -bottom-32 right-0 size-[360px] rounded-full bg-forge-500/20 blur-3xl" style={{ animationDelay: "-4s" }} />
        <Link href="/" className="relative flex items-center gap-2"><span className="grid size-8 place-items-center rounded-md bg-gradient-to-br from-accent-500 to-forge-500 font-bold">F</span><span className="text-lg font-semibold">FlowForge</span></Link>
        <div className="relative">
          <h1 className="max-w-xl text-4xl font-semibold leading-[1.1] tracking-tight xl:text-5xl">
            Automate the function.<br />
            <span className="bg-gradient-to-r from-accent-100 via-slate-300 to-forge-500 bg-clip-text text-transparent">Not just the task.</span>
          </h1>
          <p className="mt-5 max-w-lg text-[15px] leading-relaxed text-slate-400">One engine runs whole business functions from the first input to a verified outcome. People step in only where judgment is needed, and every decision lands in a tamper-evident audit trail.</p>
          <div className="mt-8 grid max-w-xl gap-2.5 sm:grid-cols-2">
            {FUNCTIONS.map((f) => (
              <div key={f.name} className="rounded-lg border border-white/10 bg-white/[.04] p-3.5 backdrop-blur-sm">
                <div className="flex items-center justify-between gap-2"><span className="text-sm font-medium text-white">{f.name}</span><span className="rounded-full bg-emerald-400/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">live</span></div>
                <div className="mt-1 text-xs leading-snug text-slate-400">{f.line}</div>
              </div>
            ))}
          </div>
          <div className="mt-8 flex max-w-2xl flex-wrap gap-y-2 gap-x-1 text-[11px]">
            {STEPS.map((s, i) => (
              <span key={s} className="flex items-center gap-1.5"><span className="ff-step rounded px-2 py-1" style={{ animationDelay: `${i * 0.8}s` }}>{s}</span>{i < STEPS.length - 1 && <span className="text-slate-600">→</span>}</span>
            ))}
          </div>
        </div>
        <p className="relative text-xs text-slate-500">AI handles execution. Humans handle judgment.</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Sign in</h2>
          {SHOW_DEMO ? (
            <>
              <p className="mt-1 text-sm text-slate-500">Demo build: pick a role, then enter the <code className="rounded bg-slate-100 px-1 font-mono text-xs">DEMO_PASSWORD</code> from your <code className="rounded bg-slate-100 px-1 font-mono text-xs">.env</code>.</p>
              <div className="mt-5 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {ROLES.map((r) => (
                  <button key={r.email} type="button" onClick={() => setEmail(r.email)}
                    className={`rounded-md border px-3 py-2 text-left transition-colors ${email === r.email ? "border-accent-500 bg-accent-50" : "border-slate-200 bg-white hover:border-slate-300"}`}>
                    <div className="text-sm font-medium text-slate-900">{r.label}</div>
                    <div className="text-[11px] text-slate-500">{r.hint}</div>
                  </button>
                ))}
              </div>
            </>
          ) : (
            <p className="mt-1 text-sm text-slate-500">Use the account your administrator created for you.</p>
          )}
          <form onSubmit={submit} className="mt-5 space-y-3">
            <Field label="Email"><input className={inputCls} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
            <Field label="Password"><input className={inputCls} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
            {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
            <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>Sign in</Button>
          </form>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
