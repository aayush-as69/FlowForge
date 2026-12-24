"use client";
import { ExternalLink, Globe, FlaskConical } from "lucide-react";
import { Badge, Json, Progress, cn } from "@/components/ui";
import { scoreTone } from "@/lib/ops";
import { inr, titleCase } from "@/lib/format";

export function PolicyList({ results }) {
  if (!results?.length) return null;
  const icon = { pass: ["✓", "text-emerald-600"], warn: ["⚠", "text-amber-600"], fail: ["✕", "text-red-600"] };
  return (
    <ul className="space-y-1">
      {results.map((r) => (
        <li key={r.key + r.message} className="flex gap-2 text-sm">
          <span className={cn("w-4 shrink-0 text-center font-semibold", icon[r.status][1])}>{icon[r.status][0]}</span>
          <span className="text-slate-800">{r.message}{r.approval_role && <Badge tone="amber" className="ml-1.5">{r.approval_role} approval</Badge>}</span>
        </li>
      ))}
    </ul>
  );
}

export function VendorTable({ offers, selectedId, compact }) {
  if (!offers?.length) return null;
  return (
    <div className="overflow-x-auto rounded-md ring-1 ring-inset ring-slate-200">
      <table className="w-full min-w-[640px] text-left text-xs">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
          <tr>{["Vendor", "Unit price", "Delivery", "Rating", "Warranty", "Reliability", "vs history", "Score", ""].map((h) => <th key={h} className="px-2.5 py-2 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {offers.map((o) => {
            const sel = o.vendor_id === selectedId;
            const anomaly = o.price_delta_pct !== null && o.price_delta_pct > 15;
            return (
              <tr key={o.vendor_id} className={cn(sel && "bg-accent-50/60", !o.eligible && "text-slate-500")}>
                <td className="px-2.5 py-2 font-medium text-slate-900">{o.name}{!o.approved && <Badge tone="red" className="ml-1">unapproved</Badge>}</td>
                <td className="tnum px-2.5 py-2">{inr(o.unit_price)}</td>
                <td className="tnum px-2.5 py-2">{o.delivery_days} d</td>
                <td className="tnum px-2.5 py-2">{o.rating}</td>
                <td className="tnum px-2.5 py-2">{o.warranty_years} yr</td>
                <td className="px-2.5 py-2"><div className="flex w-24 items-center gap-1.5"><Progress value={o.reliability} tone={scoreTone(o.reliability)} label={`${o.name} reliability`} /><span className="tnum text-xs">{o.reliability}%</span></div></td>
                <td className={cn("tnum px-2.5 py-2", anomaly && "font-semibold text-amber-700")}>{o.price_delta_pct === null ? "—" : `${o.price_delta_pct > 0 ? "+" : ""}${o.price_delta_pct}%`}</td>
                <td className="tnum px-2.5 py-2">{o.eligible ? o.score.toFixed(3) : "—"}</td>
                <td className="px-2.5 py-2">
                  {sel ? <Badge tone="blue">Recommended</Badge> : o.eligible ? <Badge tone="green">#{o.rank}</Badge> : <span title={o.reasons.join("; ")} className="text-xs text-red-600">{compact ? "Excluded" : o.reasons[0]}</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function DecisionView({ out }) {
  const tone = { 1: "green", 2: "amber", 3: "orange" }[out.level];
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2"><Badge tone={tone}>Level {out.level} · {titleCase(out.outcome)}</Badge>{out.required_role && <Badge>needs {out.required_role}</Badge>}{out.approval_covered && <Badge tone="green">covered by existing approval</Badge>}</div>
      <ul className="space-y-1">
        {out.trace.map((t, i) => (
          <li key={i} className="flex gap-2 text-xs"><span className={cn("w-4 text-center font-bold", t.matched ? "text-amber-600" : "text-emerald-600")}>{t.matched ? "▲" : "✓"}</span><span className="text-slate-700"><span className="font-mono text-xs text-slate-500">{t.rule}</span> — {t.detail}</span></li>
        ))}
      </ul>
    </div>
  );
}

function MarketView({ out }) {
  if (out.status !== "researched") return <p className="text-sm text-slate-600">{out.reason || "Market research was not available for this run."}</p>;
  const { price, signals, assessment } = out;
  const tone = { in_line: "green", above_market: "amber", below_market: "amber" }[assessment.verdict];
  const sources = [...(price.sources || []), ...(signals.sources || [])].filter((u) => /^https?:\/\//.test(u));
  const live = price.delivery === "olostep";
  const hasRange = price.low != null && price.high != null && price.high > price.low && out.vendor_unit_price != null;
  const pos = hasRange ? Math.max(0, Math.min(100, ((out.vendor_unit_price - price.low) / (price.high - price.low)) * 100)) : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={tone}>{titleCase(assessment.verdict)}{assessment.delta_pct != null && ` (${assessment.delta_pct > 0 ? "+" : ""}${assessment.delta_pct}%)`}</Badge>
        <Badge tone={live ? "green" : "slate"}>{live ? <Globe className="size-3" aria-hidden /> : <FlaskConical className="size-3" aria-hidden />}{live ? "Live web research · Olostep" : "Simulated"}</Badge>
        {signals.sentiment && <Badge tone={signals.sentiment === "negative" ? "amber" : undefined}>vendor signals: {signals.sentiment}</Badge>}
      </div>
      {price.typical != null && <p className="text-sm text-slate-700">Market typical {inr(price.typical)}{price.low != null && price.high != null && ` (range ${inr(price.low)} – ${inr(price.high)})`} · vendor {inr(out.vendor_unit_price)}</p>}
      {pos !== null && (
        <div aria-label="Vendor price within the market range">
          <div className="relative h-2 rounded-full bg-gradient-to-r from-emerald-100 via-slate-100 to-amber-100">
            <span className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent-600 ring-2 ring-white" style={{ left: `${pos}%` }} />
          </div>
          <div className="tnum mt-1 flex justify-between text-xs text-slate-500"><span>{inr(price.low)}</span><span>{inr(price.high)}</span></div>
        </div>
      )}
      <ul className="list-disc pl-5 text-xs text-slate-600">{assessment.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      {signals.summary && <p className="text-xs text-slate-600">{signals.summary}</p>}
      {(price.evidence || []).length > 0 && <p className="text-xs text-slate-500">Price confirmed on {price.evidence.filter((e) => e.found.includes("typical")).length} of {price.evidence.length} cited pages checked.</p>}
      {sources.length > 0 && <ul className="space-y-0.5 text-xs">{sources.map((u) => <li key={u}><a href={u} target="_blank" rel="noopener noreferrer" className="inline-flex items-start gap-1 break-all text-accent-600 hover:underline"><ExternalLink className="mt-0.5 size-3 shrink-0" aria-hidden />{u}</a></li>)}</ul>}
    </div>
  );
}

const usd = (v) => (v == null ? "—" : v >= 1e6 ? `$${(v / 1e6).toFixed(1)}M` : `$${v.toLocaleString("en-US")}`);

function CompaniesView({ out }) {
  const live = out.delivery === "crustdata";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={live ? "green" : "slate"}>{live ? <Globe className="size-3" aria-hidden /> : <FlaskConical className="size-3" aria-hidden />}{live ? "Live · Crustdata" : "Simulated"}</Badge>
        {live && <Badge>{out.credits_used} credits{out.credits_estimated ? " (estimated)" : ""}</Badge>}
      </div>
      {out.companies.length === 0 ? <p className="text-sm text-slate-600">{live ? "No companies matched these filters." : out.notes}</p> : (
        <ul className="divide-y divide-slate-100 rounded-md ring-1 ring-inset ring-slate-200">
          {out.companies.map((c, i) => (
            <li key={c.company_id ?? i} className="px-3 py-2 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3"><span className="font-medium text-slate-900">{c.name || "Unnamed company"}</span><span className="tnum text-xs text-slate-600">{usd(c.round_amount_usd)} · {c.round_date || "date unknown"}</span></div>
              <div className="text-xs text-slate-500">{[c.headquarters, c.domain, c.headcount != null && `${c.headcount} people`].filter(Boolean).join(" · ")}</div>
              {c.founders?.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-x-3 text-xs">
                  {c.founders.map((f, j) => /^https:\/\//.test(f.linkedin_url || "")
                    ? <a key={j} href={f.linkedin_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-accent-600 hover:underline">{f.name || "Founder"}<ExternalLink className="size-3" aria-hidden /></a>
                    : <span key={j} className="text-slate-700">{f.name}</span>)}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function StepOutput({ step }) {
  const o = step.output;
  if (!o) return <span className="text-xs text-slate-500">No output yet</span>;
  if (o.waiting_for) return <p className="text-sm text-slate-700">Waiting for: {o.waiting_for.map((w) => titleCase(w).toLowerCase()).join(", ")}.</p>;
  if (step.key === "find_companies" && Array.isArray(o.companies)) return <CompaniesView out={o} />;
  if (step.key === "policy_check") return <PolicyList results={o.results} />;
  if (step.key === "vendor_evaluation" && o.offers) return <div className="space-y-2"><VendorTable offers={o.offers} selectedId={o.selected?.vendor_id} compact /><p className="text-sm text-slate-700">{o.recommendation}</p></div>;
  if (step.key === "market_check" && o.status) return <MarketView out={o} />;
  if (step.key === "decision" && o.trace) return <div className="space-y-3"><DecisionView out={o} />{o.policy && <PolicyList results={o.policy.results} />}</div>;
  if (step.key === "verification" && o.checks) return (
    <ul className="space-y-1">{o.checks.map((c) => <li key={c.check} className="flex gap-2 text-sm"><span className={cn("w-4 text-center font-semibold", c.ok ? "text-emerald-600" : "text-red-600")}>{c.ok ? "✓" : "✕"}</span><span>{c.check} <span className="text-xs text-slate-500">— {c.detail}</span></span></li>)}</ul>
  );
  if (step.key === "understand" && o.extracted) return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
      {Object.entries(o.extracted).filter(([, v]) => v).map(([k, v]) => <div key={k}><dt className="text-xs uppercase text-slate-500">{titleCase(k)}</dt><dd>{k === "budget" ? inr(v) : String(v)}</dd></div>)}
    </dl>
  );
  return <Json value={o} />;
}
