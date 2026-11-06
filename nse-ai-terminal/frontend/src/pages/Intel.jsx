import { useState, Fragment } from "react";
import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { ChevronDown, ChevronRight, TrendingUp, TrendingDown } from "lucide-react";
import { LivePrice } from "../components/LivePrice";

const SUBTABS = ["Sector Rotation", "PEAD + Momentum", "Re-entry"];

const trendTone = (label = "") => {
  const u = (label || "").toUpperCase();
  if (u.includes("STRONG") || u.includes("UP") || u.includes("BULL") || u.includes("LEAD") || u.includes("IMPROV")) return "text-bull";
  if (u.includes("WEAK") || u.includes("DOWN") || u.includes("BEAR") || u.includes("LAG")) return "text-bear";
  return "text-warn";
};

const Badge = ({ tone = "amber", children }) => {
  const map = {
    green: "text-bull bg-[rgba(16,185,129,0.10)] border-[rgba(16,185,129,0.28)]",
    amber: "text-warn bg-[rgba(245,158,11,0.10)] border-[rgba(245,158,11,0.28)]",
    red: "text-bear bg-[rgba(239,68,68,0.10)] border-[rgba(239,68,68,0.28)]",
    slate: "text-slate-300 bg-white/[0.04] border-white/[0.10]",
  };
  return (
    <span className={`inline-block text-[10px] font-semibold tracking-[0.06em] uppercase px-1.5 py-0.5 rounded-sm border ${map[tone] || map.slate}`}>
      {children}
    </span>
  );
};

const peadClassTone = (cls = "") => {
  const u = (cls || "").toUpperCase();
  if (u.includes("STRONG") || u.includes("ACCEL") || u.includes("GOOD")) return "green";
  if (u.includes("DETERIOR") || u.includes("MIXED")) return "red";
  return "amber";
};

export default function Intel() {
  const [open, setOpen] = useState(null);
  const [tab, setTab] = useState("Sector Rotation");
  const { data, isLoading } = useQuery({ queryKey: ["intel"], queryFn: endpoints.intel });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const mf = data.money_flow || {};
  const pead = data.pead || {};
  const peadRows = pead.rows || [];
  const reentry = data.reentry || [];
  const isLive = data.source === "live";
  const stale = !!data.stale;

  const subtitle = `Sector rotation · PEAD · re-entry${data.as_of ? " · " + String(data.as_of).replace("T", " ") : ""}${stale ? " · refreshing…" : ""}`;

  return (
    <div className="p-4 min-h-full" data-testid="intel-page">
      <PageHeader title="Market Intelligence" subtitle={subtitle} />

      {/* Market pulse — money flow (always visible, mirrors Streamlit) */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
        <Panel title="Money Flowing In" testId="intel-strong">
          <div className="flex flex-wrap gap-2">
            {(mf.strong || []).length ? mf.strong.map((s) => (
              <span key={s} className="flex items-center gap-1.5 text-[12px] font-medium text-bull bg-[rgba(16,185,129,0.08)] border border-[rgba(16,185,129,0.24)] px-2.5 py-1 rounded-sm">
                <TrendingUp size={12} /> {s}
              </span>
            )) : <span className="text-[12px] text-slate-500">No strong inflows detected</span>}
          </div>
        </Panel>
        <Panel title="Money Flowing Out" testId="intel-weak">
          <div className="flex flex-wrap gap-2">
            {(mf.weak || []).length ? mf.weak.map((s) => (
              <span key={s} className="flex items-center gap-1.5 text-[12px] font-medium text-bear bg-[rgba(239,68,68,0.08)] border border-[rgba(239,68,68,0.24)] px-2.5 py-1 rounded-sm">
                <TrendingDown size={12} /> {s}
              </span>
            )) : <span className="text-[12px] text-slate-500">No strong outflows detected</span>}
          </div>
        </Panel>
      </div>

      {/* ai_assisted: true — Sector Rotation always visible; PEAD + Re-entry are
          reference-only (swing entries retired) and live in a closed section. */}
      <SectorTable data={data} open={open} setOpen={setOpen} />

      <details className="mt-4 terminal-panel" data-testid="intel-signals-ref">
        <summary className="px-3 py-2 text-[11px] uppercase tracking-wider text-slate-500 cursor-pointer select-none">
          Signals (reference · swing entries retired)
        </summary>
        <div className="p-3">
          <div className="flex items-center gap-1 mb-4 border-b border-white/[0.08] overflow-x-auto" data-testid="intel-subtabs">
            {SUBTABS.filter((t) => t !== "Sector Rotation").map((t) => (
              <button
                key={t}
                onClick={() => setTab(t)}
                data-testid={`subtab-${t}`}
                className={`px-3 py-2 text-[12px] font-medium whitespace-nowrap border-b-2 -mb-px transition-colors ${
                  tab === t
                    ? "border-[var(--accent-cyan)] text-white"
                    : "border-transparent text-slate-500 hover:text-slate-300"
                }`}
              >
                {t}
              </button>
            ))}
          </div>
          {tab !== "Re-entry" && <PeadPanel pead={pead} rows={peadRows} isLive={isLive} />}
          {tab === "Re-entry" && <ReentryPanel rows={reentry} isLive={isLive} />}
        </div>
      </details>
    </div>
  );
}

function SectorTable({ data, open, setOpen }) {
  return (
    <Panel title={`Sector Rotation · ${data.sectors?.length || 0} sectors`} className="p-0" testId="intel-sectors">
      <table className="w-full border-collapse">
        <thead>
          <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
            <th className="px-3 py-2 text-left font-medium w-8">#</th>
            <th className="px-3 py-2 text-left font-medium">Sector</th>
            <th className="px-3 py-2 text-right font-medium">Score</th>
            <th className="px-3 py-2 text-left font-medium">Trend</th>
            <th className="px-3 py-2 text-right font-medium">1D</th>
            <th className="px-3 py-2 text-right font-medium">5D</th>
            <th className="px-3 py-2 text-right font-medium">1M</th>
            <th className="px-3 py-2 text-right font-medium">Breadth</th>
            <th className="px-3 py-2 text-right font-medium">Vol Exp</th>
            <th className="px-3 py-2 w-8"></th>
          </tr>
        </thead>
        <tbody>
          {data.sectors?.map((s) => (
            <Fragment key={s.name}>
              <tr onClick={() => setOpen(open === s.name ? null : s.name)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                <td className="px-3 py-2 text-left font-mono text-[12px] text-slate-500">{s.rank}</td>
                <td className="px-3 py-2 text-left text-[13px] text-white font-medium">{s.name}</td>
                <td className="px-3 py-2 text-right font-mono text-[13px] accent-cyan tabular-nums">{fmtNum(s.score, 1)}</td>
                <td className={`px-3 py-2 text-left text-[11px] font-medium ${trendTone(s.trend_label)}`}>{s.trend_icon} {s.trend_label}</td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${s.return_1d >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(s.return_1d)}</td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${s.return_5d >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(s.return_5d)}</td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${s.return_1m >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(s.return_1m)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(s.breadth_pct, 0)}%</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(s.vol_expansion, 2)}x</td>
                <td className="px-3 py-2 text-slate-500">{open === s.name ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
              </tr>
              {open === s.name && s.leaders?.length > 0 && (
                <tr className="bg-[var(--bg-base)]">
                  <td colSpan={10} className="px-3 py-3">
                    <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mb-2">Sector Leaders</div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                      {s.leaders.map((l) => (
                        <div key={l.symbol} className="bg-white/[0.03] rounded-sm px-2.5 py-2">
                          <div className="flex items-center justify-between">
                            <span className="font-mono text-[12px] text-white">{l.symbol}</span>
                            <span className="text-[9px] tracking-[0.1em] uppercase text-slate-500">{l.status}</span>
                          </div>
                          <div className="flex items-center gap-2 text-[10px] font-mono text-slate-400 mt-1">
                            <span>RS {fmtNum(l.rs_score, 0)}</span>
                            <span>MoM {fmtNum(l.momentum_score, 0)}</span>
                            <span>RSI {fmtNum(l.rsi, 0)}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function Kpi({ label, value, tone = "text-white" }) {
  return (
    <div className="terminal-panel px-3 py-2.5">
      <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500">{label}</div>
      <div className={`text-[18px] font-semibold tabular-nums mt-0.5 ${tone}`}>{value}</div>
    </div>
  );
}

function PeadPanel({ pead, rows, isLive }) {
  const scanTime = pead.generated_at ? String(pead.generated_at).slice(-8) : "—";
  return (
    <div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <Kpi label="Candidates" value={pead.buy_count ?? "—"} tone="text-bull" />
        <Kpi label="Watch" value={pead.watch_count ?? "—"} tone="text-warn" />
        <Kpi label="Top Sector" value={pead.top_sector || "—"} />
        <Kpi label="Scan Time" value={scanTime} tone="text-slate-300" />
      </div>
      <Panel title={`PEAD + Momentum · ${rows.length} candidates`} className="p-0" testId="intel-pead">
        {!isLive && (
          <div className="px-3 py-2 text-[11px] text-warn border-b border-white/[0.06]">
            Live PEAD scan unavailable — showing last-known intel.
          </div>
        )}
        <div className="overflow-x-auto">
          <table className="w-full border-collapse min-w-[820px]">
            <thead>
              <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                <th className="px-3 py-2 text-left font-medium">Symbol</th>
                <th className="px-3 py-2 text-left font-medium">PEAD Class</th>
                <th className="px-3 py-2 text-left font-medium">Sector</th>
                <th className="px-3 py-2 text-right font-medium">Earnings</th>
                <th className="px-3 py-2 text-right font-medium">Tech</th>
                <th className="px-3 py-2 text-right font-medium">Combined</th>
                <th className="px-3 py-2 text-right font-medium">RSI</th>
                <th className="px-3 py-2 text-right font-medium">ADX</th>
                <th className="px-3 py-2 text-right font-medium">Vol</th>
                <th className="px-3 py-2 text-center font-medium">Signal</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr><td colSpan={10} className="px-3 py-6 text-center text-[12px] text-slate-500">No PEAD signals in the latest scan.</td></tr>
              )}
              {rows.map((r) => (
                <tr key={r.symbol} className={`border-b border-white/[0.04] ${r.signal === "BUY" ? "bg-[rgba(16,185,129,0.05)]" : ""}`}>
                  <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{r.symbol}</td>
                  <td className="px-3 py-2 text-left"><Badge tone={peadClassTone(r.pead_class)}>{r.pead_class || "—"}</Badge></td>
                  <td className="px-3 py-2 text-left text-[12px] text-slate-400">{r.sector || "—"}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(r.earnings_score, 0)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(r.tech_score, 0)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[13px] accent-cyan tabular-nums">{fmtNum(r.combined_score, 1)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.rsi == null ? "—" : fmtNum(r.rsi, 1)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.adx == null ? "—" : fmtNum(r.adx, 1)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{r.vol_ratio == null ? "—" : fmtNum(r.vol_ratio, 2) + "x"}</td>
                  <td className="px-3 py-2 text-center"><Badge tone={r.signal === "BUY" ? "green" : "amber"}>{r.signal || "—"}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

function ReentryPanel({ rows, isLive }) {
  return (
    <Panel title={`Re-entry Candidates · ${rows.length}`} className="p-0" testId="intel-reentry">
      {!isLive && (
        <div className="px-3 py-2 text-[11px] text-warn border-b border-white/[0.06]">
          Live re-entry scan unavailable — showing last-known intel.
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse min-w-[820px]">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <th className="px-3 py-2 text-left font-medium">Symbol</th>
              <th className="px-3 py-2 text-right font-medium">Orig Exit</th>
              <th className="px-3 py-2 text-left font-medium">Exit Date</th>
              <th className="px-3 py-2 text-right font-medium">Days</th>
              <th className="px-3 py-2 text-right font-medium">Current</th>
              <th className="px-3 py-2 text-center font-medium">Near EMA21</th>
              <th className="px-3 py-2 text-right font-medium">RSI</th>
              <th className="px-3 py-2 text-right font-medium">ADX</th>
              <th className="px-3 py-2 text-right font-medium">Conf</th>
              <th className="px-3 py-2 text-center font-medium">Signal</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={10} className="px-3 py-6 text-center text-[12px] text-slate-500">No re-entry candidates in the last 30 days.</td></tr>
            )}
            {rows.map((r) => (
              <tr key={r.symbol} className={`border-b border-white/[0.04] ${r.reentry_signal ? "bg-[rgba(16,185,129,0.05)]" : ""}`}>
                <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{r.symbol}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.original_exit_price == null ? "—" : fmtINR(r.original_exit_price)}</td>
                <td className="px-3 py-2 text-left text-[12px] text-slate-400">{r.original_exit_date || "—"}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.days_since_exit ?? "—"}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums"><LivePrice symbol={r.symbol} /></td>
                <td className="px-3 py-2 text-center text-[11px]">{r.near_ema21 ? <span className="text-bull">Yes</span> : <span className="text-slate-500">No</span>}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.rsi == null ? "—" : fmtNum(r.rsi, 1)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{r.adx == null ? "—" : fmtNum(r.adx, 1)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{r.confidence == null ? "—" : fmtNum(r.confidence, 0)}</td>
                <td className="px-3 py-2 text-center"><Badge tone={r.reentry_signal ? "green" : "amber"}>{r.reentry_signal ? "RE-ENTER" : "WATCH"}</Badge></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
