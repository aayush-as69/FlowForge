"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { safeNext } from "@/lib/safe-redirect.mjs";
import { Button, Field, inputCls } from "@/components/ui";
import AuthShell from "@/components/AuthShell";
import PasswordInput from "@/components/PasswordInput";

const ROLES = [
  { email: "admin@flowforge.demo", label: "Admin", hint: "Everything, incl. policy edits" },
  { email: "manager@flowforge.demo", label: "Manager", hint: "Approve Level 2 · manager sign-off" },
  { email: "approver@flowforge.demo", label: "Approver", hint: "Review exceptions" },
  { email: "requester@flowforge.demo", label: "Requester", hint: "Submit & track requests" },
  { email: "auditor@flowforge.demo", label: "Auditor", hint: "Read-only audit access" },
];

// Role shortcuts exist only when the build opts in (NEXT_PUBLIC_DEMO_LOGIN=1); production builds show a plain form.
const SHOW_DEMO = process.env.NEXT_PUBLIC_DEMO_LOGIN === "1";

function LoginForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [email, setEmail] = useState(SHOW_DEMO ? "admin@flowforge.demo" : "");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // "signin" | "demo" | null
  const [features, setFeatures] = useState({ demo_login: false, password_reset: false });

  useEffect(() => {
    // Optional features (one-click demo, password reset) are offered only when the server says they are switched on.
    api("/auth/config").then((c) => setFeatures({ demo_login: !!c?.demo_login, password_reset: !!c?.password_reset })).catch(() => {});
  }, []);

  async function go(kind, path, body) {
    setBusy(kind);
    setError(null);
    try {
      await api(path, { method: "POST", body });
      router.replace(next);
    } catch (err) {
      setError(err.message);
      setBusy(null);
    }
  }

  const submit = (e) => { e.preventDefault(); go("signin", "/auth/login", { email, password, remember }); };

  return (
    <AuthShell>
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Sign in</h1>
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
      <form onSubmit={submit} className="mt-5 space-y-3.5">
        <Field label="Email"><input className={inputCls} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={!!busy} autoCapitalize="none" spellCheck={false} /></Field>
        <PasswordInput id="password" label="Password" value={password} onChange={setPassword} autoComplete="current-password" disabled={!!busy} />
        <div className="flex items-center justify-between gap-3 text-sm">
          <label className="flex items-center gap-2 text-slate-600">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} disabled={!!busy} className="size-4 rounded border-slate-300 accent-accent-600" />
            Remember me
          </label>
          {features.password_reset && <Link href="/forgot-password" className="text-accent-700 hover:underline">Forgot password?</Link>}
        </div>
        {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy === "signin"} disabled={!!busy}>{busy === "signin" ? "Signing in…" : "Sign in"}</Button>
      </form>
      {features.demo_login && (
        <div className="mt-6 border-t border-slate-200 pt-5">
          <Button type="button" size="lg" className="w-full" loading={busy === "demo"} disabled={!!busy} onClick={() => go("demo", "/auth/demo-login")}>
            {busy === "demo" ? "Opening the demo…" : "Try the demo"}
          </Button>
          <p className="mt-2 text-center text-xs text-slate-500">Explore with sample data, no account needed. The session lasts one hour.</p>
        </div>
      )}
    </AuthShell>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
