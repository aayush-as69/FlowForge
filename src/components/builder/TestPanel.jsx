"use client";
import { Play } from "lucide-react";
import { Button, cn, inputCls } from "@/components/ui";
import { OUTCOMES } from "@/lib/builder";
import Problems from "./Problems";
import { RUN_META } from "./meta";

const OUTCOME_TONE = { auto: "text-emerald-700", approval: "text-amber-700", blocked: "text-red-700" };

export default function TestPanel({ text, onText, onRun, busy, run, problems, stale, states }) {
  const res = run?.res;
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">Dry run with the current steps. Nothing is saved and nobody is asked. Results are painted on the canvas.</p>
      <label className="block text-xs font-medium text-slate-700" htmlFor="try-text">Test request</label>
      <textarea id="try-text" aria-label="Test request" className={`${inputCls} h-20 py-2`} value={text} onChange={(e) => onText(e.target.value)} />
      <Button variant="primary" size="sm" loading={busy} disabled={!text.trim()} onClick={onRun}><Play className="size-3.5" />Run test</Button>
      <Problems items={problems} />
      {res && (
        <div data-testid="dry-run" className={cn(stale && "opacity-60")}>
          <div className={cn("text-sm font-semibold", OUTCOME_TONE[res.outcome] || "text-slate-900")}>Result: {OUTCOMES[res.outcome]}{res.role ? ` (${res.role})` : ""}</div>
          {stale && <p className="mt-0.5 text-xs text-amber-700">Steps changed since this run. Run the test again to refresh the canvas.</p>}
          <ol className="mt-2 space-y-1.5 text-xs text-slate-700">
            {res.trace.map((t) => {
              const st = states?.[t.id]?.state || "passed";
              return (
                <li key={t.id} className="flex gap-2 rounded-md bg-slate-50 p-2 ring-1 ring-inset ring-slate-200">
                  <span aria-hidden className="mt-1 size-2 shrink-0 rounded-full" style={{ background: RUN_META[st]?.fill }} />
                  <span><b>{t.name}</b> — {t.result}: {t.detail}</span>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}
