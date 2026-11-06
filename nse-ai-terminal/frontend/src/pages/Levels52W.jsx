import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";

// ai_assisted: true — retired Vivek/OUR (Phase-9) state columns hidden behind SHOW_RETIRED.
const SHOW_RETIRED = false;

const BAND_STYLE = {
  AT_HIGH: { label: "AT HIGH", cls: "text-bull bg-[rgba(16,185,129,0.14)] border-[rgba(16,185,129,0.32)]" },
  NEAR_HIGH: { label: "NEAR HIGH", cls: "text-bull/80 bg-[rgba(16,185,129,0.07)] border-[rgba(16,185,129,0.18)]" },
  AT_LOW: { label: "AT LOW", cls: "text-bear bg-[rgba(239,68,68,0.14)] border-[rgba(239,68,68,0.32)]" },
  NEAR_LOW: { label: "NEAR LOW", cls: "text-bear/80 bg-[rgba(239,68,68,0.07)] border-[rgba(239,68,68,0.18)]" },
};

const stateTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("BUY")) return "text-bull";
  if (u.includes("HOLD") || u.includes("WAIT")) return "text-warn";
  if (u.includes("AVOID") || u.includes("EXIT") || u.includes("SELL")) return "text-bear";
  return "text-slate-500";
};

// Volume ratio is only meaningful against a completed session. During an open
// session levels_52w reads the last close, so the value is labelled rather than
// silently presented as today's.
const VolCell = ({ row }) => {
  const vr = row.vol_ratio;
  if (vr === null || vr === undefined) return <span className="text-slate-600">—</span>;
  return (
    <span className={row.volume_surge ? "text-warn font-medium" : "text-slate-400"}>
      {fmtNum(vr, 1)}×
    </span>
  );
};

function LevelTable({ rows, isHigh, emptyNote }) {
  const navigate = useNavigate();
  const extremeLabel = isHigh ? "52W High" : "52W Low";
  const distLabel = isHigh ? "From High" : "From Low";

  if (!rows.length) {
    return <div className="px-4 py-8 text-center text-[12px] text-slate-500">{emptyNote}</div>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse min-w-[880px]">
        <thead>
          <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
            <th className="px-3 py-2 text-left font-medium">Symbol</th>
            <th className="px-3 py-2 text-right font-medium">CMP</th>
            <th className="px-3 py-2 text-right font-medium">{extremeLabel}</th>
            <th className="px-3 py-2 text-right font-medium">{distLabel}</th>
            <th className="px-3 py-2 text-right font-medium">Range Pos</th>
            <th className="px-3 py-2 text-right font-medium">Vol</th>
            {SHOW_RETIRED && <th className="px-3 py-2 text-left font-medium">VIVEK</th>}
            {SHOW_RETIRED && <th className="px-3 py-2 text-left font-medium">OUR</th>}
            <th className="px-3 py-2 text-left font-medium" title="Proximity to the 52-week extreme: AT / NEAR the 52W high or low">Band</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const band = BAND_STYLE[r.band] || { label: r.band || "—", cls: "text-slate-400 bg-white/[0.04] border-white/[0.08]" };
            const dist = isHigh ? r.pct_from_high : r.pct_from_low;
            return (
              <tr
                key={`${r.symbol}-${r.band}`}
                onClick={() => navigate(`/stock/${r.symbol}`)}
                className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer"
              >
                <td className="px-3 py-2 text-left">
                  <div className="font-mono text-[13px] text-white font-medium">{r.symbol}</div>
                  <div className="text-[10px] text-slate-500 truncate max-w-[190px]">{r.company || ""}</div>
                </td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-200 tabular-nums">{fmtNum(r.close)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">
                  {fmtNum(isHigh ? r.high_52w : r.low_52w)}
                </td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${isHigh ? "text-bull" : "text-bear"}`}>
                  {fmtPct(dist)}
                </td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">
                  {r.range_pos === null || r.range_pos === undefined ? "—" : `${(r.range_pos * 100).toFixed(0)}%`}
                </td>
                <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums"><VolCell row={r} /></td>
                {SHOW_RETIRED && <td className={`px-3 py-2 text-left text-[11px] font-medium ${stateTone(r.vivek_state)}`}>{r.vivek_state || "—"}</td>}
                {SHOW_RETIRED && (
                  <td className={`px-3 py-2 text-left text-[11px] font-medium ${stateTone(r.our_state)}`}>
                    {r.our_state || "—"}
                    {r.our_score !== null && r.our_score !== undefined && (
                      <span className="text-slate-500 ml-1 font-mono">{fmtNum(r.our_score, 0)}</span>
                    )}
                  </td>
                )}
                <td className="px-3 py-2 text-left">
                  <span className={`text-[9px] tracking-[0.08em] font-medium px-1.5 py-0.5 rounded-sm border ${band.cls}`}>
                    {band.label}
                  </span>
                  {r.stale && (
                    <span className="ml-1 text-[9px] tracking-[0.08em] px-1.5 py-0.5 rounded-sm border text-warn bg-[rgba(245,158,11,0.1)] border-[rgba(245,158,11,0.28)]">
                      STALE
                    </span>
                  )}
                  {r.note && <div className="text-[10px] text-slate-500 mt-0.5">{r.note}</div>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function Levels52W() {
  const [tab, setTab] = useState("highs");
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["levels52w"],
    queryFn: endpoints.levels52w,
  });

  if (isLoading) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  if (isError || !data) {
    return (
      <div className="p-4 min-h-full" data-testid="levels52w-page">
        <PageHeader title="52-Week Levels" subtitle="unavailable" />
        <Panel title="Data Health" className="p-4">
          <div className="text-[12px] text-bear">Could not load the 52-week scan.</div>
          <div className="text-[11px] text-slate-500 mt-1 font-mono">{String(error?.message || "request failed")}</div>
        </Panel>
      </div>
    );
  }

  const highs = data.highs || [];
  const lows = data.lows || [];
  const c = data.counts || {};
  const rows = tab === "highs" ? highs : lows;

  return (
    <div className="p-4 min-h-full" data-testid="levels52w-page">
      <PageHeader
        title="52-Week Levels"
        subtitle={`prices as of ${data.data_timestamp || "unknown"} · ${data.eligible ?? 0} of ${data.scanned ?? 0} with full 52W history`}
      />

      {data.error && (
        <div className="mb-4 px-3 py-2 border border-[rgba(239,68,68,0.3)] bg-[rgba(239,68,68,0.08)]">
          <div className="text-[11px] text-bear font-medium">Scan error — tables below are empty, not empty-because-nothing-qualified.</div>
          <div className="text-[10px] text-slate-400 font-mono mt-0.5">{data.error}</div>
        </div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label={`At High (≤${data.at_pct ?? "—"}%)`} value={c.at_high ?? 0} tone="bull" />
        <Metric label={`Near High (≤${data.near_pct ?? "—"}%)`} value={c.near_high ?? 0} tone="default" />
        <Metric label={`At Low (≤${data.at_pct ?? "—"}%)`} value={c.at_low ?? 0} tone="bear" />
        <Metric label={`Near Low (≤${data.near_pct ?? "—"}%)`} value={c.near_low ?? 0} tone="default" />
      </div>

      {(data.session_partial || data.stale_symbols > 0 || data.skipped_short_history > 0) && (
        <div className="mb-4 px-3 py-2 border border-white/[0.08] bg-[var(--bg-card)] text-[11px] text-slate-400 space-y-0.5">
          {data.session_partial && (
            <div>
              <span className="text-warn font-medium">Session still open</span> — volume is read from the last completed
              close ({data.volume_asof || "—"}), so volume ratios are not today's.
            </div>
          )}
          {data.stale_symbols > 0 && (
            <div><span className="text-warn font-medium">{data.stale_symbols} symbol(s)</span> a session behind, marked STALE.</div>
          )}
          {data.skipped_short_history > 0 && (
            <div>{data.skipped_short_history} symbol(s) excluded — under 252 sessions of history.</div>
          )}
        </div>
      )}

      <div className="flex gap-px mb-px bg-white/[0.06] border border-white/[0.08] border-b-0">
        {[["highs", `52W Highs (${highs.length})`], ["lows", `52W Lows (${lows.length})`]].map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            data-testid={`levels52w-tab-${k}`}
            className={`px-4 py-2 text-[11px] tracking-[0.1em] uppercase font-medium ${
              tab === k ? "bg-[var(--bg-elevated)] text-white" : "bg-[var(--bg-card)] text-slate-500 hover:text-slate-300"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <Panel title={tab === "highs" ? "At / Near 52-Week High" : "At / Near 52-Week Low"} className="p-0" testId="levels52w-table">
        <LevelTable
          rows={rows}
          isHigh={tab === "highs"}
          emptyNote={
            data.error
              ? "Scan failed — see the error above."
              : `No symbol is within ${data.near_pct ?? "—"}% of its 52-week ${tab === "highs" ? "high" : "low"}.`
          }
        />
      </Panel>

      <p className="text-[11px] text-slate-500 mt-3">
        Proximity to a 52-week extreme is context, not a signal — a stock at its high may be breaking out or exhausted.
        Decision-support only; confirm on the chart before acting.
      </p>
    </div>
  );
}

const Metric = ({ label, value, tone }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", warn: "text-warn", cyan: "accent-cyan" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4">
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value}</div>
    </div>
  );
};
