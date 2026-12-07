"use client";
import { Plus } from "lucide-react";
import { Badge, Button, Card, CardHeader, Field, inputCls } from "@/components/ui";
import { OUTCOMES, ROLES, newTestCase } from "@/lib/builder";

const sel = `${inputCls} pr-7`;

export default function CaseEditor({ cases, onChange, results, disabled }) {
  const patch = (i, p) => onChange(cases.map((c, j) => (j === i ? { ...c, ...p } : c)), `case${i}`);
  return (
    <Card>
      <CardHeader title="Test cases" subtitle="Describe a request and what should happen. All cases must pass before this version can be published." />
      <div className="space-y-3 p-4">
        {!cases.length && <p className="text-sm text-slate-500">No test cases yet. Publishing needs at least one.</p>}
        {cases.map((c, i) => {
          const r = results?.results?.find((x) => x.name === c.name);
          return (
            <div key={i} className="rounded-lg p-3 ring-1 ring-inset ring-slate-200">
              <div className="flex flex-wrap items-center gap-2">
                <input aria-label={`Name of case ${i + 1}`} className={`${inputCls} max-w-xs`} disabled={disabled} value={c.name} onChange={(e) => patch(i, { name: e.target.value })} />
                {r && <Badge tone={r.passed ? "green" : "red"}>{r.passed ? "passing" : "failing"}</Badge>}
                {!disabled && <button type="button" className="ml-auto text-xs text-slate-500 hover:text-red-700" onClick={() => onChange(cases.filter((_, j) => j !== i))}>Remove</button>}
              </div>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <Field label="Amount"><input aria-label={`Amount for case ${i + 1}`} className={inputCls} disabled={disabled} value={c.fields?.amount ?? ""} onChange={(e) => patch(i, { fields: { ...(c.fields || {}), ...(e.target.value === "" ? { amount: undefined } : { amount: Number(e.target.value) || 0 }) } })} /></Field>
                <Field label="Expected outcome">
                  <select aria-label={`Expected outcome for case ${i + 1}`} className={sel} disabled={disabled} value={c.expect.outcome} onChange={(e) => patch(i, { expect: { outcome: e.target.value, ...(e.target.value === "approval" && c.expect.role ? { role: c.expect.role } : {}) } })}>
                    {Object.entries(OUTCOMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </Field>
                {c.expect.outcome === "approval" && (
                  <Field label="Approver role"><select className={sel} disabled={disabled} value={c.expect.role || ""} onChange={(e) => patch(i, { expect: { outcome: "approval", ...(e.target.value ? { role: e.target.value } : {}) } })}><option value="">any</option>{ROLES.map((x) => <option key={x}>{x}</option>)}</select></Field>
                )}
              </div>
              {r && !r.passed && <p className="mt-2 text-xs text-red-700">Expected {r.expected}, got {r.actual}.</p>}
            </div>
          );
        })}
        {!disabled && <Button size="sm" onClick={() => onChange([...cases, newTestCase(cases.length + 1)])}><Plus className="size-3.5" />Add test case</Button>}
      </div>
    </Card>
  );
}
