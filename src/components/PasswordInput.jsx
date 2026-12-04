"use client";
import { useState } from "react";
import { inputCls } from "@/components/ui";

// Password field with a show/hide control. The toggle is a real button (keyboard reachable, announces its state).
export default function PasswordInput({ id, label, hint, value, onChange, autoComplete, minLength, disabled, invalid }) {
  const [shown, setShown] = useState(false);
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-slate-700">{label}</label>
      <div className="relative">
        <input id={id} className={`${inputCls} pr-16`} type={shown ? "text" : "password"} autoComplete={autoComplete} value={value}
          onChange={(e) => onChange(e.target.value)} required minLength={minLength} disabled={disabled} aria-invalid={invalid || undefined}
          autoCapitalize="none" spellCheck={false} aria-describedby={hint ? `${id}-hint` : undefined} />
        <button type="button" onClick={() => setShown((s) => !s)} aria-controls={id} aria-label={shown ? "Hide password" : "Show password"}
          className="absolute inset-y-0 right-0 rounded-r-md px-3 text-xs font-medium text-slate-500 hover:text-slate-800 focus-visible:outline-2 focus-visible:outline-accent-500">
          {shown ? "Hide" : "Show"}
        </button>
      </div>
      {hint && <span id={`${id}-hint`} className="mt-1 block text-[11px] text-slate-500">{hint}</span>}
    </div>
  );
}
