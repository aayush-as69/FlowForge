// Per-type look of the canvas nodes (literal class names so Tailwind can see them).
import { Bell, Flag, Inbox, ScanText, ShieldCheck, UserCheck } from "lucide-react";

export const TYPE_META = {
  trigger: { icon: Inbox, label: "Incoming request", chip: "bg-slate-800 text-slate-50", text: "text-slate-700" },
  extract: { icon: ScanText, label: "Understand request", chip: "bg-sky-100 text-sky-700", text: "text-sky-700", dot: "#0ea5e9" },
  rule: { icon: ShieldCheck, label: "Policy check", chip: "bg-violet-100 text-violet-700", text: "text-violet-700", dot: "#8b5cf6" },
  approval: { icon: UserCheck, label: "Human approval", chip: "bg-teal-100 text-teal-700", text: "text-teal-700", dot: "#14b8a6" },
  notify: { icon: Bell, label: "Notify", chip: "bg-slate-100 text-slate-600", text: "text-slate-600", dot: "#64748b" },
  outcome: { icon: Flag, label: "Outcome", chip: "bg-slate-800 text-slate-50", text: "text-slate-700" },
};

// Dry-run result of a step → card ring, chip colour and label.
export const RUN_META = {
  passed: { label: "Passed", ring: "border-emerald-400 ring-2 ring-emerald-100", chip: "bg-emerald-50 text-emerald-700", fill: "#10b981" },
  flagged: { label: "Flagged", ring: "border-amber-400 ring-2 ring-amber-100", chip: "bg-amber-50 text-amber-800", fill: "#f59e0b" },
  waiting: { label: "Needs approval", ring: "border-amber-400 ring-2 ring-amber-100", chip: "bg-amber-50 text-amber-800", fill: "#f59e0b" },
  blocked: { label: "Blocked", ring: "border-red-400 ring-2 ring-red-100", chip: "bg-red-50 text-red-700", fill: "#ef4444" },
  skipped: { label: "Skipped", ring: "border-slate-300 border-dashed", chip: "bg-slate-100 text-slate-600", fill: "#94a3b8" },
  unreached: { label: "Not reached", ring: "border-slate-200 opacity-60", chip: "bg-slate-100 text-slate-500", fill: "#cbd5e1" },
};

export const PALETTE = ["rule", "approval", "notify"];
