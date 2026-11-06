import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../../lib/api";
import { ANSWER_COLOR, MEDALS, Pill, SectionHeader, Metric } from "./helpers";

function TodaysShortlist({ o }) {
  const rows = o.shortlist || [];
  if (!rows.length) return null;
  return (
    <div>
      <SectionHeader icon="🔥" title="Today's Multibagger Research Shortlist" color="#2196F3" />
      <div className="text-[11px] text-slate-500 mb-2.5">
        Top {rows.length} of the frozen Radar Top-10 for <b>{o.snapshot_date || "—"}</b>. Conviction V2 &amp; TS are read
        verbatim from the telemetry store — <b className="text-slate-400">no likelihood score or projected return is shown</b>.
      </div>
      {rows.map((r) => (
        <div key={r.symbol} className="rounded-lg mb-2 px-4 py-3 bg-white/[0.025] border border-white/[0.07]" style={{ borderLeft: "4px solid #2196F3" }}>
          <div className="flex items-baseline gap-2.5 flex-wrap">
            <span className="text-[20px] leading-none">{MEDALS[r.rank] || r.rank}</span>
            <span className="text-[16px] font-bold text-white">{r.symbol}</span>
            <span className="text-[11px] text-slate-500">{r.sector}</span>
            <span className="flex-1" />
            <span className="text-[11px] text-slate-500">Conviction V2</span>
            <span className="text-[18px] font-extrabold text-[#2196F3]">{r.conviction != null ? Number(r.conviction).toFixed(0) : "—"}</span>
            <span className="text-[11px] text-slate-500 ml-1.5">TS</span>
            <span className="text-[14px] font-bold text-bull">{r.ts_grounded}/{r.ts_total}</span>
          </div>
          <div className="mt-1.5 flex gap-1.5 items-center flex-wrap">
            <Pill color="#2196F3">{r.theme}</Pill>
            {r.needs_review && <Pill color="#FF9800">HUMAN REVIEW</Pill>}
          </div>
          <div className="text-[12px] text-slate-400 italic mt-2 leading-relaxed pl-2.5" style={{ borderLeft: "2px solid rgba(255,255,255,0.1)" }}>
            {r.thesis}
          </div>
          <div className="text-[11px] text-slate-500 mt-2">
            Main risk <span className="text-bear font-semibold">{r.main_risk}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

function ValidationStatus({ o }) {
  const v = o.validation || {};
  const rows = [
    ["Discovery Funnel", v.discovery_funnel || "—", "#FF9800"],
    ["Conviction V2", v.conviction_v2 || "—", "#2196F3"],
    ["Outcome Engine", v.outcome_engine || "—", "#4CAF50"],
    [`First ${v.first_maturity_horizon || 30}D maturity`, v.first_maturity_date || "pending", "#9C27B0"],
  ];
  return (
    <div>
      <SectionHeader icon="📊" title="Validation Status" />
      <div className="flex flex-col gap-1.5">
        {rows.map(([label, value, color]) => (
          <div key={label} className="flex gap-2.5 items-center rounded-sm px-3 py-2 bg-white/[0.02] border border-white/[0.06]" style={{ borderLeft: `3px solid ${color}` }}>
            <span className="text-[11px] text-slate-500 font-semibold min-w-[150px]">{label}</span>
            <span className="text-[12px] text-slate-300">{value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function LiveCohort({ o }) {
  const c = o.cohort || {};
  const horizons = c.horizons || [];
  return (
    <div>
      <SectionHeader icon="🧪" title="Live Outcome Cohort" />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        <Metric label="Radar Top-10" value={String(c.top10 || 0)} hint="frozen recommendations" />
        <Metric label="Control" value={String(c.control || 0)} hint="cap-matched, not selected" />
        <Metric label="Pending outcomes" value={String(c.pending || 0)} hint="awaiting maturity" />
        <Metric label="Matured outcomes" value={String(c.matured || 0)} hint="priced & elapsed" />
      </div>
      {horizons.length > 0 && (
        <div className="text-[11px] text-slate-500 mt-1.5">
          {c.outcomes_total || 0} observations = {(c.top10 || 0) + (c.control || 0)} stocks × {horizons.length} horizons ({horizons.map((h) => `${h}D`).join(", ")}).
          Status: <b className="text-slate-400">{(c.matured || 0) === 0 ? "pending maturity" : "accruing"}</b>.
        </div>
      )}
    </div>
  );
}

function ResearchEvidence({ o }) {
  const research = o.research || {};
  const symbols = o.cohort_symbols || Object.keys(research);
  if (!Object.keys(research).length) return null;
  return (
    <div>
      <SectionHeader icon="🧪" title="Research Evidence — Transformation Signals (TS1–TS5)" />
      <div className="text-[11px] text-slate-500 mb-2">
        Answers, evidence and source/page are the frozen ResearchProfile captured on the recommendation date. UNKNOWN is
        shown honestly — the system reports absence of evidence rather than inventing an answer.
      </div>
      {symbols.map((sym) => {
        const rows = research[sym] || [];
        if (!rows.length) return null;
        const yes = rows.filter((r) => r.answer === "YES").length;
        return (
          <details key={sym} className="mb-1.5 rounded-lg bg-white/[0.02] border border-white/[0.06] px-3 py-2">
            <summary className="cursor-pointer select-none text-[12px] font-semibold text-slate-200">
              {sym} <span className="text-slate-500 font-normal">— {yes}/5 grounded</span>
            </summary>
            <div className="mt-2">
              {rows.map((r) => {
                const color = ANSWER_COLOR[r.answer] || "#9E9E9E";
                return (
                  <div key={r.id} className="mb-1.5 pl-2.5 py-1" style={{ borderLeft: `3px solid ${color}` }}>
                    <div className="flex items-center gap-2 flex-wrap">
                      <Pill color={color} style={{ fontSize: 10, padding: "1px 8px" }}>{r.answer}</Pill>
                      <span className="text-[12px] font-semibold text-slate-300">{r.id} · {r.label}</span>
                    </div>
                    {r.evidence && <div className="text-[11px] text-slate-400 mt-0.5 leading-relaxed">{r.evidence}</div>}
                    {r.source && <div className="text-[10px] text-indigo-300/70 mt-0.5">Source: {r.source}{r.source_page ? ` · p.${r.source_page}` : ""}</div>}
                  </div>
                );
              })}
            </div>
          </details>
        );
      })}
    </div>
  );
}

function KronosStatus({ o }) {
  const k = o.kronos || {};
  const conf = k.confirmations || {};
  const any = k.any_confirmation || Object.values(conf).some((v) => v != null);
  const confTxt = any
    ? ["5D", "10D", "20D"].map((h) => `${h}: ${conf[h]}`).join(" · ")
    : "5D / 10D / 20D confirmation not wired — recorded as metadata only.";
  return (
    <div>
      <SectionHeader icon="🤖" title="Kronos" color="#B39DDB" />
      <div className="rounded-md px-3.5 py-2.5 bg-[rgba(126,87,194,0.06)]" style={{ border: "1px solid #7E57C233", borderLeft: "3px solid #7E57C2" }}>
        <div className="text-[12px] font-bold text-[#B39DDB]">STATUS: {k.status || "PROMISING / RESEARCH ONLY"}</div>
        <div className="text-[11px] text-slate-400 mt-1">{confTxt}</div>
        <div className="text-[11px] text-bear font-semibold mt-1.5">Kronos does NOT affect Conviction V2.</div>
        {k.note && <div className="text-[10px] text-slate-500 mt-1">{k.note}</div>}
      </div>
    </div>
  );
}

function DataQuality({ o }) {
  const dq = o.data_quality || {};
  const freshColor = dq.freshness === "fresh" ? "#4CAF50" : dq.freshness === "stale" ? "#FF9800" : "#9E9E9E";
  const age = typeof dq.snapshot_age_days === "number" ? `${dq.snapshot_age_days}d old` : "age unknown";
  return (
    <div>
      <SectionHeader icon="🔎" title="Data Quality" />
      <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
        <Metric label="Snapshot freshness" value={String(dq.freshness || "unknown").toUpperCase()} hint={age} />
        <Metric label="Entry prices" value={`${dq.priced || 0}/${dq.n || 0}`} hint="Top-10 priced" />
        <Metric label="Evidence-grounded" value={`${dq.grounded || 0}/${dq.n || 0}`} hint="≥1 TS signal from disclosures" />
      </div>
      <div className="text-[11px] mt-1.5" style={{ color: freshColor }}>
        ResearchProfile attached: {dq.with_research || 0}/{dq.n || 0} · Control priced: {dq.control_priced || 0}/{dq.control_n || 0}
      </div>
    </div>
  );
}

export default function LiveValidation() {
  const { data: o, isLoading } = useQuery({
    queryKey: ["radar-validation"],
    queryFn: endpoints.radarValidation,
    refetchInterval: 60000,
    refetchIntervalInBackground: false,
  });

  if (isLoading) return <div className="h-64 terminal-panel animate-pulse" />;

  return (
    <div>
      <div className="text-[11px] text-slate-500 mb-3">
        Display-only view of the live forward-validation experiment. It reads the isolated telemetry store and never alters
        any score, the Discovery Funnel, Conviction V2, the Outcome Engine, or Kronos.
      </div>
      {!o?.available ? (
        <div className="text-[12px] text-slate-400 rounded-lg bg-white/[0.02] border border-white/[0.06] px-4 py-4">
          {o?._error
            ? `Live validation store not available yet (${o._error}).`
            : "No live cohort recorded yet. Freeze a Radar Top-10 snapshot to start the forward experiment."}
        </div>
      ) : (
        <>
          {/* Cohort badge — this subtab reads the immutable Outcome-Engine store */}
          <div className="flex gap-2.5 flex-wrap items-center mb-3 text-[10px] tracking-[0.04em]" data-testid="validation-cohort-badge">
            <span className="px-2 py-0.5 rounded-sm font-extrabold text-amber-300 bg-[rgba(245,158,11,0.1)] border border-[rgba(245,158,11,0.28)]">
              ❄ {o.cohort_label || "FROZEN HISTORICAL COHORT"}
            </span>
            {o.snapshot_date && <span className="text-slate-600">snapshot <b className="text-slate-300">{o.snapshot_date}</b></span>}
            <span className="text-slate-600">source <b className="text-slate-300">Outcome Engine</b></span>
          </div>
          <TodaysShortlist o={o} />
          <ValidationStatus o={o} />
          <LiveCohort o={o} />
          {/* ai_assisted: true — dense evidence panels collapsed by default. */}
          <details className="mt-3" data-testid="radar-lv-details">
            <summary className="text-[11px] uppercase tracking-wider text-slate-500 cursor-pointer select-none mb-2">Details</summary>
            <ResearchEvidence o={o} />
            <KronosStatus o={o} />
            <DataQuality o={o} />
          </details>
        </>
      )}
    </div>
  );
}
