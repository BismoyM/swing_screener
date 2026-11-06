import { useState } from "react";
import { CLASS_COLOR, EQ_LABEL, EQ_COLOR, PILLARS, Pill, SectionHeader, Metric, Bar, fo } from "./helpers";

function EvidenceCard({ sig, sector }) {
  const eq = sig.evidence_quality || "UNAVAILABLE";
  const color = EQ_COLOR[eq] || "#555";
  const badge = sector ? "SECTOR THEME" : EQ_LABEL[eq] || "";
  return (
    <div className="rounded-sm px-3 py-2 mb-1.5 bg-white/[0.02]" style={{ border: `1px solid ${color}33`, borderLeft: `3px solid ${color}` }}>
      <div className="flex items-center gap-2 flex-wrap mb-1">
        <span className="text-[13px] font-semibold text-slate-100">{sig.label}</span>
        <Pill color={color} style={{ fontSize: 10, padding: "1px 8px" }}>{badge}</Pill>
        {!sector && sig.confidence && <Pill color="#777" style={{ fontSize: 10, padding: "1px 8px" }}>{sig.confidence}</Pill>}
      </div>
      <div className="text-[12px] text-slate-400">{sig.metric}</div>
      {sector ? (
        <div className="text-[10px] text-slate-500 mt-0.5">
          Sector themes describe industry positioning, not financial outcomes. Context only, not a transformation signal.
        </div>
      ) : (
        sig.source && <div className="text-[10px] text-slate-500 mt-0.5">Source: {sig.source}</div>
      )}
    </div>
  );
}

function WhatIsChanging({ p }) {
  const sigs = p.active_transformations || [];
  const financial = sigs.filter((s) => s.evidence_quality === "DERIVED" && s.direction === "POSITIVE");
  const sector = sigs.filter((s) => s.evidence_quality === "SECTOR_CLASSIFIED");
  const unavailable = sigs.filter((s) => s.evidence_quality === "UNAVAILABLE");
  return (
    <div>
      <SectionHeader title="What Is Changing?" />
      {financial.length ? (
        <>
          <div className="text-[12px] font-semibold text-slate-300 mb-1.5">Measurable Financial Transformations <span className="text-slate-500 font-normal italic">(derived from reported data)</span></div>
          {financial.map((s, i) => <EvidenceCard key={i} sig={s} />)}
        </>
      ) : (
        <div className="text-[12px] text-slate-500 py-2">
          No measurable financial transformation detected. Revenue, earnings, and margin data did not meet thresholds.
        </div>
      )}
      {sector.length > 0 && (
        <>
          <div className="text-[12px] font-semibold text-slate-300 mt-3 mb-1.5">Sector Theme Positioning <span className="text-slate-500 font-normal italic">(sector classification — not measured outcome)</span></div>
          {sector.map((s, i) => <EvidenceCard key={i} sig={s} sector />)}
        </>
      )}
      {unavailable.length > 0 && (
        <details className="mt-2 group">
          <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300 select-none">
            DATA UNAVAILABLE — {unavailable.length} types require filing data not in yfinance
          </summary>
          <div className="mt-1.5 pl-3">
            {unavailable.map((s, i) => (
              <div key={i} className="text-[11px] text-slate-400">• <b>{s.label}</b>: {s.metric}</div>
            ))}
            <div className="text-[10px] text-slate-600 italic mt-1">
              Order book, capacity, exports, new products, etc. require quarterly filing data not available from yfinance. Never inferred from sector or price.
            </div>
          </div>
        </details>
      )}
    </div>
  );
}

function TrendLine({ t }) {
  if (!t || !t.years?.length || !t.values?.length) return null;
  const cells = t.years.map((yr, i) => {
    const v = t.values[i];
    const r = t.growth_rates?.[i];
    const vStr = v != null ? `₹${(v / 1e7).toFixed(0)}Cr` : "N/A";
    const rStr = r != null ? `${r >= 0 ? "+" : ""}${r.toFixed(1)}%` : "—";
    return `${yr}: ${vStr} (${rStr})`;
  });
  return (
    <div className="text-[12px] text-slate-500 py-0.5">
      <b className="text-slate-400">{t.metric_name}</b>
      {t.is_accelerating ? <span className="text-bull"> — ACCELERATING</span> : ""}: {cells.join(" | ")}
    </div>
  );
}

function BusinessQuality({ p }) {
  const de = p.debt_to_equity;
  const deNote = de != null && de < 0.5 ? "Low leverage" : de != null && de > 1.5 ? "High leverage — monitor" : "Moderate";
  const trends = [p.revenue_trend, p.ebitda_trend, p.pat_trend].filter(Boolean);
  return (
    <div>
      <SectionHeader title="Business Quality" />
      <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
        <Metric label="ROE (%)" value={fo(p.roe_pct, { suffix: "%" })} hint="Return on Equity" />
        <Metric label="ROCE (%)" value={fo(p.roce_pct, { suffix: "%" })} hint="Return on Capital Employed" />
        <Metric label="D/E Ratio" value={fo(de, { dec: 2 })} hint={deNote} />
        <Metric label="FCF (Cr)" value={fo(p.fcf_cr, { dec: 0, prefix: "₹" })} hint="Operating CF − Capex" />
        <Metric label="EBITDA Margin" value={fo(p.ebitda_margin_latest_pct, { suffix: "%" })} hint="Latest annual" />
        <Metric label="P/E (trailing)" value={fo(p.pe_trailing, { dec: 1, suffix: "x" })} hint={p.pe_trailing ? "Valuation data available" : "P/E not available"} />
      </div>
      {trends.length > 0 && (
        <div className="mt-3">
          <div className="text-[12px] font-semibold text-slate-300 mb-1">Multi-Year Financial Trend <span className="text-slate-500 font-normal italic">(from yfinance.financials)</span></div>
          {trends.map((t, i) => <TrendLine key={i} t={t} />)}
        </div>
      )}
    </div>
  );
}

function MarketConfirmation({ p }) {
  const gc = p.vivek_golden_cross === true ? "Yes" : p.vivek_golden_cross === false ? "No" : "N/A";
  return (
    <div>
      <SectionHeader title="Market Confirmation" />
      <div className="text-[11px] text-cyan-300/80 bg-cyan-500/[0.06] border border-cyan-500/20 rounded-sm px-3 py-2 mb-2 leading-relaxed">
        Context only — not part of the Business Transformation or Earnings score.
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        <Metric label="RSI" value={fo(p.rsi, { dec: 1 })} hint="14-period" />
        <Metric label="ADX" value={fo(p.adx, { dec: 1 })} hint="Trend strength" />
        <Metric label="Vol Ratio" value={fo(p.vol_ratio, { dec: 1, suffix: "x" })} hint="vs 20-day avg" />
        <Metric label="Vs 200DMA" value={fo(p.price_vs_200d_pct, { suffix: "%" })} hint="Price vs 200-day EMA" />
        <Metric label="1M Return" value={fo(p.ret_1m_pct, { suffix: "%" })} />
        <Metric label="3M Return" value={fo(p.ret_3m_pct, { suffix: "%" })} />
      </div>
      {/* ai_assisted: true — retired Vivek/OUR strategy context, collapsed by default. */}
      <details className="mt-2">
        <summary className="text-[11px] text-slate-500 cursor-pointer select-none">Retired strategy context</summary>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mt-2">
          <Metric label="OUR Score" value={p.our_score != null ? String(p.our_score) : "N/A"} hint={`Setup: ${p.our_setup_type || "N/A"}`} />
          <Metric label="VIVEK Signal" value={p.vivek_signal || "N/A"} hint={`Trend: ${p.vivek_trend || "N/A"}`} />
        </div>
        <div className="text-[11px] text-slate-500 mt-1.5">
          Golden Cross = {gc} | EMA Alignment = {p.vivek_ema_alignment || "N/A"}
        </div>
      </details>
    </div>
  );
}

function PillarScores({ p }) {
  return (
    <div>
      <SectionHeader title="Six Pillar Scores" />
      {PILLARS.map(([key, label, color]) => {
        let display = p[key] || 0;
        let note = "";
        if (key === "score_risk") {
          display = 100 - (p[key] || 0);
          note = ` (Risk ${p[key] || 0} → inverted ${display})`;
        }
        if (key === "score_valuation" && !p.valuation_data_available) note = " (P/E n/a — neutral 50)";
        return <Bar key={key} label={label + note} value={display} color={color} />;
      })}
    </div>
  );
}

export default function DeepDive({ candidates = [] }) {
  const symbols = candidates.map((c) => c.symbol).filter(Boolean);
  const [sel, setSel] = useState(symbols[0] || "");
  if (!symbols.length)
    return <div className="text-[13px] text-slate-500 py-6">No candidates loaded. Use the Radar Table tab to run a scan first.</div>;

  const p = candidates.find((c) => c.symbol === sel) || candidates[0];
  const clColor = CLASS_COLOR[p.classification] || "#555";
  const dc = p.data_completeness_pct || 0;
  const dcColor = dc < 40 ? "#F44336" : dc < 70 ? "#FF9800" : "#4CAF50";
  const mcap = p.market_cap_cr != null ? `₹${Number(p.market_cap_cr).toFixed(0)}Cr` : "N/A";
  const risks = p.top_risks || [];
  const musts = p.what_must_happen || [];
  const gaps = p.data_gaps || [];

  return (
    <div>
      <div className="flex items-center gap-2 mb-3">
        <span className="text-[11px] text-slate-500">Select company</span>
        <select
          value={sel}
          onChange={(e) => setSel(e.target.value)}
          className="bg-[var(--bg-card)] border border-white/[0.08] rounded-sm text-[12px] text-slate-200 px-2 h-8 min-w-[200px]"
        >
          {symbols.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>

      <div className="rounded-lg px-5 py-4 mb-3 bg-white/[0.025] border border-white/[0.08]" style={{ borderLeft: `5px solid ${clColor}` }}>
        <div className="flex items-center gap-5">
          <div className="text-center min-w-[64px]">
            <div className="text-[46px] font-black leading-none" style={{ color: clColor }}>{p.conviction_score ?? 0}</div>
            <div className="text-[8px] tracking-[0.2em] text-slate-500 font-semibold">RADAR</div>
          </div>
          <div className="flex-1">
            <div className="text-[19px] font-bold text-white leading-tight">{p.symbol} — {p.company_name}</div>
            <div className="text-[12px] text-slate-500 mt-1">{p.sector} · {mcap}</div>
            <div className="mt-2"><Pill color={clColor} solid style={{ fontWeight: 700, letterSpacing: "0.5px" }}>{p.classification_icon}</Pill></div>
          </div>
        </div>
      </div>

      <div className="text-[11px] mb-1.5" style={{ color: dcColor }}>
        Data completeness: {dc}% · Updated: {p.data_timestamp || "—"}
      </div>
      {p.why && (
        <div className="text-[13px] text-slate-300 rounded-sm px-3.5 py-2.5 my-2.5 bg-[rgba(33,150,243,0.08)]" style={{ borderLeft: "3px solid #2196F3" }}>
          {p.why}
        </div>
      )}

      <WhatIsChanging p={p} />
      <BusinessQuality p={p} />
      <MarketConfirmation p={p} />
      <div className="border-t border-white/[0.08] my-4" />
      <PillarScores p={p} />

      {risks.length > 0 && (
        <div>
          <SectionHeader title="Top Risks" color="#F44336" />
          {risks.map((r, i) => (
            <div key={i} className="text-[12px] text-slate-400 px-2.5 py-1 mb-1" style={{ borderLeft: "3px solid #F44336" }}>{r}</div>
          ))}
        </div>
      )}
      {musts.length > 0 && (
        <div>
          <SectionHeader title="What Must Happen Next" color="#4CAF50" />
          {musts.map((m, i) => (
            <div key={i} className="text-[12px] text-slate-400 px-2.5 py-1 mb-1" style={{ borderLeft: "3px solid #4CAF50" }}>{m}</div>
          ))}
        </div>
      )}
      {gaps.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300 select-none">
            Data Gaps ({gaps.length} fields unavailable) — {dc}% completeness
          </summary>
          <div className="mt-1.5 pl-3">
            {gaps.map((g, i) => <div key={i} className="text-[11px] text-slate-400">• {g}</div>)}
            <div className="text-[10px] text-slate-600 italic mt-1">Missing data is never substituted with estimates. Scores are scaled to available data only.</div>
          </div>
        </details>
      )}
    </div>
  );
}
