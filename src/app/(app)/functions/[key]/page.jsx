"use client";
import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useAuth } from "@/components/AuthProvider";
import { Async, Badge, Button, Card, CardHeader, EmptyState, PageHeader, StatusBadge, inputCls } from "@/components/ui";
import { problemsOf } from "@/lib/builder";

// Generic page for functions defined as data (a published builder workflow). Procurement has its own richer page.
export default function FunctionPage() {
  const { key } = useParams();
  const { can } = useAuth();
  const router = useRouter();
  const fn = useApi(`/functions/${key}`);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const start = async (def) => {
    setBusy(true); setError(null);
    try {
      const wf = await api(`/builder/definitions/${def.id}/run`, { method: "POST", body: { text } });
      router.push(`/workflows/${wf.id}`);
    } catch (e) { setError(problemsOf(e)[0]); setBusy(false); }
  };

  return (
    <Async state={fn}>
      {(f) => (
        <>
          <PageHeader title={f.name} subtitle={f.description} eyebrow={<Link href="/functions" className="hover:underline">Functions</Link>} />
          {!f.definition ? (
            <EmptyState title="No published workflow yet" hint="Publish one in the Workflow Builder to run this function." />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader title="How it runs" subtitle={f.outcome} />
                <ol className="space-y-2 p-4 text-sm">
                  {f.definition.steps.map((s, i) => (
                    <li key={i} className="flex items-center gap-2"><span className="tnum w-5 text-slate-400">{i + 1}</span>{s.name}<Badge>{s.type}</Badge></li>
                  ))}
                </ol>
              </Card>
              <Card>
                <CardHeader title="Submit a request" subtitle="Describe it in plain words; the workflow decides what needs a person." />
                <div className="space-y-2 p-4">
                  <label htmlFor="fn-text" className="block text-xs font-medium text-slate-600">Request</label>
                  <textarea id="fn-text" className={`${inputCls} h-24 py-2`} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Team lunch ₹3,200" disabled={!can("workflows:operate")} />
                  {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
                  <Button variant="primary" size="sm" loading={busy} disabled={!text.trim() || !can("workflows:operate")} onClick={() => start(f.definition)}>Start workflow</Button>
                </div>
              </Card>
            </div>
          )}
          <Card className="mt-4">
            <CardHeader title="Recent runs" />
            {f.recent.length === 0 ? <p className="p-4 text-sm text-slate-500">Nothing has run yet.</p> : (
              <ul className="divide-y divide-slate-100">
                {f.recent.map((w) => (
                  <li key={w.id}><Link href={`/workflows/${w.id}`} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-slate-50"><span className="truncate">{w.title}</span><StatusBadge status={w.status} /></Link></li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </Async>
  );
}
