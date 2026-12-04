// A miniature of one run, so a first-time visitor sees what FlowForge does before signing in. Static content, clearly labelled illustrative.
const STEPS = [
  { n: 1, name: "Understand", line: "Request details extracted and validated" },
  { n: 2, name: "Plan", line: "Budget and policy checks completed" },
  { n: 3, name: "Human decision", line: "Manager approval required", human: true },
  { n: 4, name: "Execute & verify", line: "Purchase processed and evidence recorded" },
];

export default function WorkflowPreview({ className = "" }) {
  return (
    <figure className={`rounded-xl border border-white/10 bg-white/[.05] p-4 text-left shadow-xl shadow-black/20 ${className}`}
      aria-label="Illustrative procurement workflow: understand, plan, human decision, execute and verify, outcome recorded">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <span className="text-[10px] font-semibold uppercase tracking-[.14em] text-slate-400">Procurement request</span>
        <span className="rounded-full bg-emerald-400/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">Verified</span>
        <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-medium text-slate-300">Purchase request submitted</span>
      </div>
      <div className="mt-1.5 text-sm font-medium text-white">New equipment procurement</div>
      <ol className="mt-3 space-y-1.5">
        {STEPS.map((s, i) => (
          <li key={s.n} className="ff-rise flex items-start gap-3 rounded-lg bg-white/[.04] px-3 py-2" style={{ animationDelay: `${0.3 + i * 0.9}s` }}>
            <span className={`${s.human ? "ff-wait" : "ff-tick"} mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-[10px] font-semibold ${s.human ? "bg-amber-400/20 text-amber-300 ring-1 ring-amber-400/50" : "bg-emerald-400/15 text-emerald-300"}`}
              style={s.human ? undefined : { animationDelay: `${0.5 + i * 0.9}s` }} aria-hidden>
              {s.human ? "!" : "✓"}
            </span>
            <span className="min-w-0">
              <span className="block text-[13px] font-medium text-slate-100">{s.n} · {s.name}</span>
              <span className="block text-xs leading-snug text-slate-400">{s.line}</span>
            </span>
          </li>
        ))}
      </ol>
      <div className="ff-rise mt-3 flex items-center justify-between gap-2 border-t border-white/10 pt-2.5 text-[11px]" style={{ animationDelay: "4.2s" }}>
        <span className="font-medium text-emerald-300">Outcome recorded</span>
        <span className="text-slate-500">Illustrative workflow</span>
      </div>
    </figure>
  );
}
