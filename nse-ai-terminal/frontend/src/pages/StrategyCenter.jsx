import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtPct, fmtNum } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { RetiredBanner } from "../components/RetiredBanner"; // ai_assisted: true
import { AlertTriangle, Bot } from "lucide-react";

// ── tone helpers ────────────────────────────────────────────────────────────
const stateTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("FAVORABLE") && !u.includes("UN")) return "green";
  if (u.includes("UNFAVORABLE")) return "red";
  if (u.includes("NEUTRAL")) return "amber";
  return "slate";
};

const vivekTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("CONFIRMED_BUY") || u === "BUY") return "green";
  if (u.includes("SELL") || u.includes("DEATH") || u.includes("CLOSE")) return "red";
  return "slate";
};

const categoryTone = (c = "") => {
  const u = (c || "").toUpperCase();
  if (u.includes("VIVEK")) return "green"; // strongest confluence
  if (u.includes("OUR")) return "cyan";
  return "violet"; // KRONOS ONLY
};

const actionTone = (label = "") => {
  const u = (label || "").toUpperCase();
  if (u.includes("CONFIRMED")) return "green";
  if (u.includes("STALE")) return "amber";
  return "slate";
};

const TONE = {
  green: "text-bull bg-[rgba(16,185,129,0.10)] border-[rgba(16,185,129,0.28)]",
  amber: "text-warn bg-[rgba(245,158,11,0.10)] border-[rgba(245,158,11,0.28)]",
  red: "text-bear bg-[rgba(239,68,68,0.10)] border-[rgba(239,68,68,0.28)]",
  cyan: "accent-cyan bg-[rgba(34,211,238,0.08)] border-[rgba(34,211,238,0.26)]",
  violet: "accent-violet bg-[rgba(139,92,246,0.10)] border-[rgba(139,92,246,0.28)]",
  slate: "text-slate-300 bg-white/[0.04] border-white/[0.10]",
};

const Badge = ({ tone = "slate", children }) => (
  <span className={`inline-block text-[10px] font-semibold tracking-[0.06em] uppercase px-1.5 py-0.5 rounded-sm border ${TONE[tone] || TONE.slate}`}>
    {children}
  </span>
);

// Build "5D +3.3% (p=1.00)  10D +8.9% (p=1.00)  20D +19.4% (p=1.00)"
const kronosLine = (byH = {}) =>
  [5, 10, 20]
    .map((h) => {
      const cell = byH[String(h)] || byH[h];
      if (!cell || cell.exp_move_pct == null) return null;
      const p = cell.prob_up == null ? "—" : Number(cell.prob_up).toFixed(2);
      return `${h}D ${fmtPct(cell.exp_move_pct, 1)} (p=${p})`;
    })
    .filter(Boolean)
    .join("   ");

export default function StrategyCenter() {
  const { data, isLoading } = useQuery({ queryKey: ["strategy"], queryFn: endpoints.strategyCenter });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const run = data.run || {};
  const vp = data.vivek_primary || {};
  const confluence = data.confluence || [];
  const shadow = data.our_shadow || [];
  const kronos = data.kronos || {};
  const discoveries = kronos.discoveries || [];
  const regime = data.regime || {};
  const isDemo = data.source === "demo";
  const dataFresh = run.data_fresh;
  const isStale = data.stale_data || dataFresh === false;

  return (
    <div className="p-4 min-h-full" data-testid="strategy-page">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <PageHeader title="Strategy Decision" subtitle="Retired strategies (history)" />
      </div>
      <RetiredBanner>Retired 2026-11: Vivek / Phase-9 entries are off. History only.</RetiredBanner>

      {/* Meta row */}
      <div className="text-[11px] font-mono text-slate-400 mb-3 flex items-center gap-2 flex-wrap">
        <span>Run: <span className="text-slate-200">{run.run_timestamp || "—"}</span></span>
        <span className="text-slate-600">|</span>
        <span><span className="text-slate-200">{fmtNum(run.symbols_processed || 0, 0)}</span> symbols</span>
        <span className="text-slate-600">|</span>
        <span>Data: <span className="text-slate-200">{run.data_source || "—"}</span>{" "}
          <span className={dataFresh ? "text-bull" : "text-bear"}>({dataFresh ? "Fresh" : "Stale"})</span>
        </span>
      </div>

      {/* ai_assisted: true — retired panels collapsed by default */}
      <details open={false} className="mb-4" data-testid="strategy-retired-panels">
        <summary className="cursor-pointer select-none text-[11px] uppercase tracking-[0.14em] text-slate-500 hover:text-slate-300 mb-3">Retired signal panels</summary>
      {/* Stale banner */}
      {isStale && (
        <div className="mb-4 flex items-start gap-2 rounded-md border border-[rgba(245,158,11,0.30)] bg-[rgba(245,158,11,0.08)] px-3 py-2.5" data-testid="strategy-stale">
          <AlertTriangle size={15} className="text-warn mt-0.5 shrink-0" />
          <div>
            <div className="text-[12px] font-semibold text-warn">DATA STATUS: STALE</div>
            <div className="text-[11px] text-slate-400 mt-0.5">VIVEK signals are not considered actionable until fresh market data is available.</div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-4">
        {/* VIVEK PRIMARY */}
        <Panel title="VIVEK Primary" testId="strategy-vivek">
          <div className="mb-2 flex items-center gap-2">
            <Badge tone={actionTone(vp.label)}>{vp.label || vp.action || "WAIT"}</Badge>
            <span className="text-[11px] text-slate-500">{vp.sub}</span>
          </div>
          {vp.signals?.length ? (
            <table className="w-full border-collapse">
              <tbody>
                {vp.signals.map((s, i) => (
                  <tr key={s.symbol + i} className="border-b border-white/[0.04]">
                    <td className="py-1.5 text-left font-mono text-[13px] text-white font-medium">{s.symbol}</td>
                    <td className="py-1.5 text-right text-[11px] text-slate-500 font-mono">{s.signal_time}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="text-[12px] text-slate-500">None today.</div>
          )}
          {vp.open_positions?.length > 0 && (
            <div className="mt-3 pt-2 border-t border-white/[0.06]">
              <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mb-1">Open positions</div>
              {vp.open_positions.map((s, i) => (
                <div key={s.symbol + i} className="flex items-center justify-between text-[12px] py-0.5">
                  <span className="font-mono text-slate-200">{s.symbol}</span>
                  <span className="font-mono text-slate-500 text-[11px]">{s.signal_time}</span>
                </div>
              ))}
            </div>
          )}
        </Panel>

        {/* CONFLUENCE */}
        <Panel title="Confluence" testId="strategy-confluence">
          <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mb-2">VIVEK + OUR agree</div>
          {confluence.length ? (
            <div className="flex flex-wrap gap-1.5">
              {confluence.map((s) => (
                <span key={s} className="font-mono text-[12px] text-bull bg-[rgba(16,185,129,0.10)] border border-[rgba(16,185,129,0.28)] rounded-sm px-1.5 py-0.5">{s}</span>
              ))}
            </div>
          ) : (
            <div className="text-[12px] text-slate-500">CONFLUENCE: <em className="text-slate-600">none</em></div>
          )}
        </Panel>

        {/* OUR RESEARCH / SHADOW */}
        <Panel title="Our Research / Shadow" testId="strategy-shadow">
          <div className="text-[11px] text-warn mb-2 flex items-center gap-1">
            <AlertTriangle size={12} /> NOT VIVEK-approved. Research / shadow only.
          </div>
          {shadow.length ? (
            <table className="w-full border-collapse">
              <tbody>
                {shadow.map((r, i) => (
                  <tr key={r.symbol + i} className="border-b border-white/[0.04]">
                    <td className="py-1.5 text-left font-mono text-[13px] text-white font-medium">{r.symbol}</td>
                    <td className="py-1.5 text-right font-mono text-[12px] accent-cyan tabular-nums">{fmtNum(r.our_score, 0)}</td>
                    <td className="py-1.5 text-right text-[11px] pl-2"><Badge tone={vivekTone(r.vivek_state)}>{r.vivek_state}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="text-[12px] text-slate-500">None today.</div>
          )}
        </Panel>
      </div>
      </details>

      {/* KRONOS DISCOVERIES */}
      <Panel
        title={
          <span className="flex items-center gap-2">
            <Bot size={15} className="accent-violet" />
            Kronos Discoveries · {kronos.count ?? discoveries.length}
            <span className="text-[10px] font-normal text-slate-500 normal-case tracking-normal">short-horizon (5–20D) confirmation</span>
          </span>
        }
        testId="strategy-kronos"
      >
        {regime.label && (
          <div className="mb-3 flex items-center gap-2 text-[11px]">
            <span className="text-slate-500 uppercase tracking-[0.14em] text-[10px]">Regime</span>
            <Badge tone={stateTone(regime.label === "BULL" ? "FAVORABLE" : regime.label === "BEAR" ? "UNFAVORABLE" : "NEUTRAL")}>{regime.label}</Badge>
            {regime.description && <span className="text-slate-500">{regime.description}</span>}
          </div>
        )}
        {kronos.available === false ? (
          <div className="text-[12px] text-slate-500 py-2">
            Kronos — confirmation layer unavailable this run (pipeline continued; no other section affected).
          </div>
        ) : discoveries.length === 0 ? (
          <div className="text-[12px] text-slate-500 py-2">No favorable Kronos discoveries today.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {discoveries.map((d, i) => (
              <div key={d.symbol + i} className="terminal-panel p-3" data-testid="kronos-card">
                <div className="flex items-center gap-2 flex-wrap mb-1.5">
                  <span className="font-mono text-[14px] text-white font-semibold">{d.symbol}</span>
                  <Badge tone={stateTone(d.state)}>{d.state}</Badge>
                  <Badge tone={categoryTone(d.category)}>{d.category}</Badge>
                </div>
                <div className="font-mono text-[12px] text-slate-300">
                  Kronos: {kronosLine(d.by_h) || "n/a"}
                </div>
                <div className="text-[11px] text-slate-500 mt-1">
                  OUR: <span className="text-slate-300">{d.our ? `${fmtNum(d.our.score, 0)} ${d.our.state}` : "—"}</span>
                  {"  |  "}VIVEK: <span className={TONE[vivekTone(d.vivek)]?.split(" ")[0] || "text-slate-300"}>{d.vivek}</span>
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="text-[10px] text-slate-600 mt-3 leading-relaxed border-t border-white/[0.06] pt-2">
          Research only: Kronos never creates an entry or changes any score.
        </div>
      </Panel>
    </div>
  );
}
