import { useState } from "react";
import { fmtNum } from "../../lib/format";
import { CLASS_COLOR, MEDALS, Stars, Pill } from "./helpers";

const titleCase = (s) => (s ? s.charAt(0) + s.slice(1).toLowerCase() : "");

function ShortlistCard({ c, rank, navigate }) {
  const clColor = CLASS_COLOR[c.classification] || "#555";
  const medal = MEDALS[rank] || String(rank);
  const asym = c.scale_asymmetry || "UNKNOWN";
  const tierTxt =
    `${c.tier_label || "Research Candidate"} · Active Signals ${c.active_signals ?? c.ts_score ?? 0}` +
    (c.scale_constrained ? " · scale-constrained" : "");
  return (
    <div
      onClick={() => navigate(`/stock/${c.symbol}`)}
      className="rounded-lg mb-2.5 px-4 py-3 cursor-pointer bg-white/[0.025] hover:bg-[var(--bg-elevated)] border border-white/[0.07] transition-colors"
      style={{ borderLeft: `4px solid ${clColor}` }}
    >
      <div className="flex items-baseline gap-2.5 flex-wrap">
        <span className="text-[24px] leading-none">{medal}</span>
        <span className="text-[16px] font-bold text-white">{c.company_name || c.symbol}</span>
        <span className="text-[11px] text-slate-500">{c.symbol} · {c.sector}</span>
      </div>
      <div className="mt-2 flex gap-1.5 flex-wrap">
        <Pill color={clColor}>{c.theme_label}</Pill>
        <Pill color={c.tier_color || "#777"} style={{ fontWeight: 700 }}>{tierTxt}</Pill>
        <Pill color={c.asym_color || "#777"} style={{ fontSize: 10.5, fontWeight: 700 }}>Scale asym: {asym}</Pill>
      </div>
      <div
        className="text-[12px] text-slate-400 italic mt-2.5 leading-relaxed pl-2.5"
        style={{ borderLeft: "2px solid rgba(255,255,255,0.1)" }}
      >
        &ldquo;{(c.why || "Research pending.").slice(0, 220)}&rdquo;
      </div>
      <div className="flex gap-5 flex-wrap mt-2.5 text-[11px]">
        <div><span className="text-slate-500">Potential </span><Stars n={c.potential_stars} /></div>
        <div><span className="text-slate-500">Confidence </span><span className="font-bold" style={{ color: c.confidence_color }}>{c.confidence_label}</span></div>
        <div><span className="text-slate-500">Key Risk </span><span className="font-semibold text-bear">{c.key_risk}</span></div>
      </div>
    </div>
  );
}

function CompactRow({ c, navigate }) {
  const asym = c.scale_asymmetry || "UNKNOWN";
  const cyc = (c.cyclicality || "").toUpperCase();
  const cycTxt = cyc && cyc !== "UNKNOWN" ? ` · ${titleCase(cyc)}` : "";
  const thesis = (c.why || "").slice(0, 150);
  return (
    <div
      onClick={() => navigate(`/stock/${c.symbol}`)}
      className="py-2 border-b border-white/[0.05] cursor-pointer hover:bg-white/[0.02]"
    >
      <div className="flex items-baseline">
        <span className="text-[12.5px] font-bold text-slate-200">{c.symbol}</span>
        <span className="text-[11px] text-slate-500 ml-2">{c.sector}</span>
        <span className="ml-auto text-[11px] text-slate-400 whitespace-nowrap">
          Active Signals {c.active_signals ?? c.ts_score ?? 0}{cycTxt} · <span style={{ color: c.asym_color }}>asym {asym}</span> · conv {fmtNum(c.conviction_score, 0)}
        </span>
      </div>
      {thesis && <div className="text-[11px] text-slate-500 italic mt-0.5 leading-relaxed">{thesis}</div>}
    </div>
  );
}

function CompactSection({ rows, title, color, note, navigate }) {
  if (!rows.length) return null;
  return (
    <div className="rounded-lg px-4 py-3.5 mt-3.5 bg-white/[0.02]" style={{ border: `1px solid ${color}22`, borderLeft: `3px solid ${color}` }}>
      <div className="text-[12px] font-bold tracking-[0.05em]" style={{ color }}>{title} ({rows.length})</div>
      <div className="text-[10.5px] text-slate-500 mt-0.5 mb-2.5">{note}</div>
      {rows.map((c) => <CompactRow key={c.symbol} c={c} navigate={navigate} />)}
    </div>
  );
}

export default function RadarTable({ candidates = [], navigate }) {
  const [rowsOpt, setRowsOpt] = useState("Top 10");
  const shortlist = candidates.filter((c) => c.section === "SHORTLIST");
  const watchlist = candidates.filter((c) => c.section === "WATCHLIST");
  const discoveryAll = candidates.filter((c) => c.section === "DISCOVERY");
  const review = candidates.filter((c) => c.section === "REVIEW");
  const topN = { "Top 5": 5, "Top 10": 10, "Top 20": 20, All: 9999 }[rowsOpt];
  const discovery = discoveryAll.slice(0, topN);

  if (!candidates.length)
    return <div className="text-[13px] text-slate-500 py-6">No candidates loaded. Run a scan or check data availability.</div>;

  return (
    <div>
      <div className="flex items-center justify-between mb-3.5">
        <div className="text-[11px] text-slate-500">
          Research candidates — not guaranteed multibaggers. <b className="text-slate-400">RESEARCH ONLY — NOT A TRADING SIGNAL</b>
        </div>
        <select
          value={rowsOpt}
          onChange={(e) => setRowsOpt(e.target.value)}
          className="bg-[var(--bg-card)] border border-white/[0.08] rounded-sm text-[11px] text-slate-300 px-2 h-7"
          title="Discovery rows"
        >
          {["Top 5", "Top 10", "Top 20", "All"].map((o) => <option key={o}>{o}</option>)}
        </select>
      </div>

      <div className="text-[14px] font-extrabold text-bull mt-1.5 mb-1">🔥 MULTIBAGGER SHORTLIST</div>
      <div className="text-[10.5px] text-slate-500 mb-2.5">
        Passed the transformation-evidence gate (TS 4-5, structural). Ranked by Conviction V2 — scale asymmetry shown as context.
      </div>
      {shortlist.length ? (
        shortlist.map((c, i) => <ShortlistCard key={c.symbol} c={c} rank={i + 1} navigate={navigate} />)
      ) : (
        <div className="rounded-lg px-4 py-4 mb-2.5 text-[12px] text-slate-400 bg-white/[0.02] border border-dashed border-white/20">
          No strong multibagger candidates today. No stock currently clears the transformation-evidence gate — preferable to labelling ordinary quality companies as multibaggers.
        </div>
      )}

      {shortlist.length > 0 && (
        <div className="rounded-lg px-4 py-3.5 mt-3.5 bg-white/[0.02] border border-white/[0.06]">
          <div className="text-[11px] font-bold tracking-[0.14em] text-slate-500 mb-2.5">WHY THESE STOCKS?</div>
          {shortlist.map((c, i) => (
            <div key={c.symbol} className="py-1.5 border-b border-white/[0.04] last:border-0">
              <span className="text-[13px]">{MEDALS[i + 1] || i + 1}</span>
              <span className="text-[12px] font-semibold text-slate-200 mx-2">{c.symbol}</span>
              <span className="text-[11px] text-slate-500">{c.why_reasons}</span>
            </div>
          ))}
        </div>
      )}

      <CompactSection
        rows={watchlist}
        title="📋 TRANSFORMATION WATCHLIST"
        color="#8BC34A"
        note="Early / partial structural evidence (TS 2-3), or a high-TS spike that looks cyclical rather than structural. Not yet shortlist-eligible."
        navigate={navigate}
      />
      <CompactSection
        rows={discovery}
        title="🔎 DISCOVERY CANDIDATES"
        color="#FF9800"
        note="Quantitatively interesting (growth / value / quality) but no transformation evidence yet. A high Conviction score alone does not make a multibagger."
        navigate={navigate}
      />

      {review.length > 0 && (
        <div className="rounded-lg px-4 py-3.5 mt-3.5 bg-white/[0.02] border border-white/[0.15]">
          <div className="text-[11px] font-bold tracking-[0.14em] text-slate-400 mb-2.5">
            ⚠ DATA INCOMPLETE / REVIEW ({review.length}) — not ranked in the shortlist
          </div>
          {review.map((c) => (
            <div key={c.symbol} className="py-1.5 border-b border-white/[0.04] last:border-0">
              <span className="text-[12px] font-bold text-slate-200 mr-2">{c.symbol}</span>
              <span className="text-[11px] text-slate-500">{c.company_name}</span>
              <div className="text-[11px] text-slate-500 mt-0.5">
                {c.evidence_gate_note || "Incomplete profile — review before ranking."}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
