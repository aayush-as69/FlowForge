"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/ui";
import AuthShell from "@/components/AuthShell";
import PasswordInput from "@/components/PasswordInput";

const MIN = 14;

function ResetForm() {
  const token = useSearchParams().get("token") || "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (password.length < MIN) return setError(`Use at least ${MIN} characters.`);
    if (password !== confirm) return setError("The two passwords do not match.");
    setBusy(true);
    setError(null);
    try {
      await api("/auth/reset", { method: "POST", body: { token, password } });
      setDone(true);
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  return (
    <AuthShell>
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Choose a new password</h1>
      {done ? (
        <div className="mt-5 space-y-4">
          <div role="status" className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-800">Your password has been changed.</div>
          <Button href="/login" variant="primary" size="lg" className="w-full">Sign in</Button>
        </div>
      ) : !token ? (
        <div className="mt-5 space-y-3">
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">This reset link is incomplete. Open the link from your email again, or request a new one.</div>
          <Link href="/forgot-password" className="text-sm text-accent-700 hover:underline">Request a new link</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-5 space-y-3.5">
          <PasswordInput id="new-password" label="New password" hint={`At least ${MIN} characters.`} value={password} onChange={setPassword} autoComplete="new-password" disabled={busy} />
          <PasswordInput id="confirm-password" label="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" disabled={busy} />
          {error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}{/expired|invalid/.test(error) && <> <Link href="/forgot-password" className="font-medium underline">Request a new link</Link></>}</div>}
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy} disabled={busy}>{busy ? "Saving…" : "Change password"}</Button>
        </form>
      )}
    </AuthShell>
  );
}

export default function ResetPasswordPage() {
  return <Suspense><ResetForm /></Suspense>;
}
