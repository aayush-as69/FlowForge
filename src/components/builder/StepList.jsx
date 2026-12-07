"use client";
import { ArrowDown, ArrowUp, Copy, Settings2, Trash2 } from "lucide-react";
import { Button, Card, CardHeader, cn, inputCls } from "@/components/ui";
import { STEP_TYPES, describeStep } from "@/lib/builder";
import { minIndex } from "@/lib/builderEdit";
import { PALETTE, RUN_META, TYPE_META } from "./meta";

/** The same steps as the canvas, as a plain ordered list: the keyboard / screen-reader path for every edit. */
export default function StepList({ steps, selectedId, validation, states, editable, onSelect, onPatch, onMove, onRemove, onDuplicate, onAdd }) {
  const lo = minIndex(steps);
  return (
    <Card>
      <CardHeader title="Steps as a list" subtitle="Steps run top to bottom, exactly as on the canvas. Use this list to rename, reorder or remove steps with the keyboard." />
      <div className="p-4">
        <ol aria-label="Workflow steps" className="space-y-2">
          {steps.map((s, i) => {
            const meta = TYPE_META[s.type] || TYPE_META.notify;
            const Icon = meta.icon;
            const probs = validation.byStep[s.id] || [];
            const run = states?.[s.id];
            const rm = run && RUN_META[run.state];
            return (
              <li key={s.id} className={cn("rounded-lg p-2.5 ring-1 ring-inset", s.id === selectedId ? "bg-accent-50/50 ring-accent-500" : "ring-slate-200")}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-slate-100 text-xs font-medium text-slate-600">{i + 1}</span>
                  <span className={cn("grid size-7 shrink-0 place-items-center rounded-md", meta.chip)} title={STEP_TYPES[s.type]?.label}><Icon className="size-4" aria-hidden /></span>
                  {editable
                    ? <input aria-label={`Name of step ${i + 1}`} className={`${inputCls} min-w-40 max-w-xs flex-1`} value={s.name} onChange={(e) => onPatch(i, { name: e.target.value }, `${s.id}:name`)} />
                    : <span className="font-medium text-slate-900">{s.name}</span>}
                  <span className="text-xs text-slate-500">{STEP_TYPES[s.type]?.label}</span>
                  {rm && run.state !== "unreached" && <span className={cn("rounded px-1.5 py-px text-[10px] font-semibold", rm.chip)}>{rm.label}</span>}
                  {probs.length > 0 && <span className="rounded bg-red-50 px-1.5 py-px text-[10px] font-semibold text-red-700">{probs.length === 1 ? "1 problem" : `${probs.length} problems`}</span>}
                  <span className="ml-auto flex gap-1">
                    <Button size="sm" aria-label={`${editable ? "Configure" : "Inspect"} step ${i + 1}`} onClick={() => onSelect(s.id)}><Settings2 className="size-3.5" />{editable ? "Configure" : "Inspect"}</Button>
                    {editable && (
                      <>
                        <Button size="sm" aria-label={`Move step ${i + 1} up`} disabled={i <= lo || s.type === "extract"} onClick={() => onMove(i, -1)}><ArrowUp className="size-3.5" /></Button>
                        <Button size="sm" aria-label={`Move step ${i + 1} down`} disabled={i === steps.length - 1 || s.type === "extract"} onClick={() => onMove(i, 1)}><ArrowDown className="size-3.5" /></Button>
                        <Button size="sm" aria-label={`Duplicate step ${i + 1}`} disabled={s.type === "extract"} onClick={() => onDuplicate(i)}><Copy className="size-3.5" /></Button>
                        <Button size="sm" aria-label={`Remove step ${i + 1}`} onClick={() => onRemove(i)}><Trash2 className="size-3.5" /></Button>
                      </>
                    )}
                  </span>
                </div>
                <p className="mt-1 pl-8 text-xs text-slate-500">{describeStep(s)}</p>
                {probs.length > 0 && <ul className="mt-1 list-disc pl-12 text-xs text-red-700">{probs.map((p, k) => <li key={k}>{p}</li>)}</ul>}
              </li>
            );
          })}
        </ol>
        {editable && (
          <div className="flex flex-wrap gap-2 pt-3">
            {PALETTE.map((t) => <Button key={t} size="sm" onClick={() => onAdd(t)}>+ {STEP_TYPES[t].label}</Button>)}
          </div>
        )}
      </div>
    </Card>
  );
}
