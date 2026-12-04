"use client";
import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button, Field, inputCls } from "@/components/ui";
import AuthShell from "@/components/AuthShell";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api("/auth/forgot", { method: "POST", body: { email } });
      setDone(r.message);
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  return (
    <AuthShell>
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Reset your password</h1>
      {done ? (
        <div className="mt-5 space-y-4">
          <div role="status" className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-800">{done}</div>
          <p className="text-sm text-slate-500">The link works for a short time and only once. Check your spam folder if it does not arrive.</p>
          <Link href="/login" className="text-sm text-accent-700 hover:underline">Back to sign in</Link>
        </div>
      ) : (
        <>
          <p className="mt-1 text-sm text-slate-500">Enter the email address of your account and we will send you a link to choose a new password.</p>
          <form onSubmit={submit} className="mt-5 space-y-3.5">
            <Field label="Email"><input className={inputCls} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={busy} autoCapitalize="none" spellCheck={false} /></Field>
            {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
            <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy} disabled={busy}>{busy ? "Sending…" : "Send reset link"}</Button>
          </form>
          <Link href="/login" className="mt-4 inline-block text-sm text-accent-700 hover:underline">Back to sign in</Link>
        </>
      )}
    </AuthShell>
  );
}
