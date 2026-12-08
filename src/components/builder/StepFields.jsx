"use client";
import { Plus, X } from "lucide-react";
import { Button, Field, inputCls } from "@/components/ui";
import { FIELDS, ROLES, STEP_TYPES, describeStep, opsFor, patchCondition } from "@/lib/builder";

const sel = `${inputCls} pr-7`;

function ConditionRow({ c, index, onChange, onRemove, disabled }) {
  const shown = Array.isArray(c.value) ? c.value.join(", ") : c.value ?? "";
  return (
    <div className="grid grid-cols-[1fr_5.5rem_auto] items-center gap-1.5 rounded-md bg-slate-50 p-2 ring-1 ring-inset ring-slate-200">
      <select aria-label={`Field of condition ${index + 1}`} className={sel} disabled={disabled} value={c.field} onChange={(e) => onChange({ field: e.target.value })}>{FIELDS.map((f) => <option key={f}>{f}</option>)}</select>
      <select aria-label={`Operator of condition ${index + 1}`} className={sel} disabled={disabled} value={c.op} onChange={(e) => onChange({ op: e.target.value })}>{opsFor(c.field).map((o) => <option key={o}>{o}</option>)}</select>
      {!disabled ? <button type="button" aria-label={`Remove condition ${index + 1}`} className="grid size-7 place-items-center rounded text-slate-400 hover:bg-surface hover:text-red-600" onClick={onRemove}><X className="size-3.5" /></button> : <span />}
      {c.op !== "exists" && <input aria-label={`Value of condition ${index + 1}`} className={`${inputCls} col-span-3`} disabled={disabled} value={shown} onChange={(e) => onChange({ value: e.target.value })} placeholder={c.op === "in" ? "a, b, c" : "value"} />}
    </div>
  );
}

/** The editable fields of one step. `onPatch(patch, key)` – `key` lets rapid typing coalesce into one undo step. */
export default function StepFields({ step, disabled, onPatch }) {
  const type = STEP_TYPES[step.type];
  const k = (f) => `${step.id}:${f}`;
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">{disabled ? describeStep(step) : type?.hint}</p>
      <Field label="Step name"><input className={inputCls} disabled={disabled} maxLength={100} value={step.name} onChange={(e) => onPatch({ name: e.target.value }, k("name"))} /></Field>

      {step.type === "rule" && (
        <>
          <div className="space-y-2">
            <div className="text-xs font-medium text-slate-700">Conditions <span className="font-normal text-slate-500">· all must hold</span></div>
            {step.conditions.map((c, ci) => (
              <ConditionRow key={ci} c={c} index={ci} disabled={disabled}
                onChange={(patch) => { const next = patchCondition(step, ci, patch); onPatch({ conditions: next.conditions }, k(`c${ci}`)); }}
                onRemove={() => onPatch({ conditions: step.conditions.filter((_, i) => i !== ci) })} />
            ))}
            {!disabled && <Button size="sm" onClick={() => onPatch({ conditions: [...step.conditions, { field: "amount", op: "<=", value: 0 }] })}><Plus className="size-3.5" />Add condition</Button>}
          </div>
          <Field label="If any condition fails">
            <select className={sel} disabled={disabled} value={step.on_fail} onChange={(e) => onPatch({ on_fail: e.target.value })}>
              <option value="approval">Flag the case for approval</option><option value="block">Block it and ask for a review</option>
            </select>
          </Field>
          <Field label="Message shown to reviewers"><input className={inputCls} disabled={disabled} value={step.message || ""} onChange={(e) => onPatch({ message: e.target.value }, k("message"))} /></Field>
        </>
      )}

      {step.type === "approval" && (
        <>
          <Field label="Who must approve"><select className={sel} disabled={disabled} value={step.role} onChange={(e) => onPatch({ role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></Field>
          <Field label="When"><select className={sel} disabled={disabled} value={step.when || "always"} onChange={(e) => onPatch({ when: e.target.value })}><option value="always">Always</option><option value="flagged">Only if a rule flagged the case</option></select></Field>
        </>
      )}

      {step.type === "notify" && (
        <>
          <Field label="Send by">
            <select className={sel} disabled={disabled} value={step.channel || "log"} onChange={(e) => onPatch(e.target.value === "email" ? { channel: "email", to: step.to || "requester" } : { channel: "log", to: undefined, subject: undefined })}>
              <option value="log">Audit trail only</option><option value="email">Email (real when SMTP is configured)</option>
            </select>
          </Field>
          {step.channel === "email" && <Field label="To" hint="“requester” or an address"><input className={inputCls} disabled={disabled} value={step.to || ""} onChange={(e) => onPatch({ to: e.target.value }, k("to"))} /></Field>}
          {step.channel === "email" && <Field label="Subject"><input className={inputCls} disabled={disabled} value={step.subject || ""} onChange={(e) => onPatch({ subject: e.target.value }, k("subject"))} /></Field>}
          <Field label="Message" hint="Use {item}, {amount}, {quantity}… to include request details.">
            <textarea className={`${inputCls} h-20 py-2`} disabled={disabled} value={step.message || ""} onChange={(e) => onPatch({ message: e.target.value }, k("message"))} />
          </Field>
        </>
      )}
    </div>
  );
}
