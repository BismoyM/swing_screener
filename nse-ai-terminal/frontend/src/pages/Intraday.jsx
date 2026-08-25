import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { LivePrice } from "../components/LivePrice";

const decisionTone = (d = "") => {
  const u = (d || "").toUpperCase();
  if (u.includes("BUY")) return "text-bull bg-[rgba(16,185,129,0.12)] border-[rgba(16,185,129,0.3)]";
  if (u.includes("WAIT")) return "text-warn bg-[rgba(245,158,11,0.12)] border-[rgba(245,158,11,0.3)]";
  if (u.includes("WATCH")) return "accent-violet bg-[rgba(124,107,255,0.12)] border-[rgba(124,107,255,0.3)]";
  return "text-slate-500 bg-white/[0.04] border-white/[0.08]";
};

const SIGNAL_KEYS = [
  ["vwap", "VWAP"], ["orb", "ORB"], ["ema_cross", "EMA"], ["macd_cross", "MACD"], ["vol_spike", "VOL"], ["rsi_zone", "RSI"],
];

function SignalDots({ signals = {} }) {
  return (
    <div className="flex items-center gap-1">
      {SIGNAL_KEYS.map(([k, label]) => (
        <span
          key={k}
          title={label}
          className={`text-[8px] font-mono px-1 py-0.5 rounded-sm ${signals[k] ? "text-bull bg-[rgba(16,185,129,0.14)]" : "text-slate-600 bg-white/[0.03]"}`}
        >
          {label}
        </span>
      ))}
    </div>
  );
}

export default function Intraday() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["intraday"], queryFn: endpoints.intraday });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const cands = data.candidates || [];
  const buyNow = cands.filter((c) => (c.decision || "").toUpperCase().includes("BUY")).length;
  const wait = cands.filter((c) => (c.decision || "").toUpperCase().includes("WAIT")).length;

  return (
    <div className="p-4 min-h-full" data-testid="intraday-page">
      <PageHeader title="Intraday Assistant" subtitle={`${data.market_date || ""} · snapshot ${data.as_of || ""}`} />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label="Candidates" value={cands.length} tone="default" />
        <Metric label="Buy Now" value={buyNow} tone="bull" />
        <Metric label="Wait" value={wait} tone="warn" />
        <Metric label="Decision Changed" value={data.changed_count ?? 0} tone="cyan" />
      </div>

      <Panel title="Intraday Candidates" className="p-0" testId="intraday-table">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse min-w-[900px]">
            <thead>
              <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                <th className="px-3 py-2 text-left font-medium">Symbol</th>
                <th className="px-3 py-2 text-left font-medium">Decision</th>
                <th className="px-3 py-2 text-right font-medium">Swing</th>
                <th className="px-3 py-2 text-right font-medium">ICS</th>
                <th className="px-3 py-2 text-right font-medium">Price</th>
                <th className="px-3 py-2 text-right font-medium">VWAP</th>
                <th className="px-3 py-2 text-right font-medium">RSI</th>
                <th className="px-3 py-2 text-right font-medium">Stop</th>
                <th className="px-3 py-2 text-right font-medium">Target</th>
                <th className="px-3 py-2 text-left font-medium">Signals</th>
              </tr>
            </thead>
            <tbody>
              {cands.map((c) => (
                <tr key={c.symbol} onClick={() => navigate(`/stock/${c.symbol}`)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                  <td className="px-3 py-2 text-left">
                    <div className="font-mono text-[13px] text-white font-medium flex items-center gap-1.5">
                      {c.symbol}
                      {c.decision_changed && <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent-cyan)]" title="decision changed" />}
                    </div>
                    <div className="text-[10px] text-slate-500">{c.setup || c.sector}</div>
                  </td>
                  <td className="px-3 py-2 text-left">
                    <span className={`text-[10px] tracking-[0.08em] font-medium px-1.5 py-0.5 rounded-sm border ${decisionTone(c.decision)}`}>{c.decision}</span>
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[13px] accent-cyan tabular-nums">{c.score_swing}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{c.ics}</td>
                  <td className="px-3 py-2 text-right text-slate-200 text-[12px]"><LivePrice symbol={c.symbol} /></td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(c.vwap_level)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(c.rsi, 0)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{fmtNum(c.stop)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-bull tabular-nums">{fmtNum(c.target_1)}</td>
                  <td className="px-3 py-2 text-left"><SignalDots signals={c.signals} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <p className="text-[11px] text-slate-500 mt-3">Intraday snapshot from the last session close. Confirm live VWAP/ORB before acting — decision-support only.</p>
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
