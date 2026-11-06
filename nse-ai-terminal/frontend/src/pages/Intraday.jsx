import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, changeColor } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { RetiredBanner } from "../components/RetiredBanner"; // ai_assisted: true
import { LivePrice } from "../components/LivePrice";

// intraday_v2 "selective strength": one decision a day at 10:30 (see backend get_intraday_live)
const decisionTone = (d = "") => {
  const u = (d || "").toUpperCase();
  if (u === "BOUGHT" || u === "PICK") return "text-bull bg-[rgba(16,185,129,0.12)] border-[rgba(16,185,129,0.3)]";
  if (u.includes("NOT FILLED") || u.includes("GATE")) return "text-warn bg-[rgba(245,158,11,0.12)] border-[rgba(245,158,11,0.3)]";
  if (u.includes("QUALIFIED")) return "accent-violet bg-[rgba(124,107,255,0.12)] border-[rgba(124,107,255,0.3)]";
  return "text-slate-500 bg-white/[0.04] border-white/[0.08]";
};

const STATUS_TONE = { decided: "bull", gate_closed: "warn", pending: "cyan", no_universe: "bear", no_decision: "bear", market_closed: "default", paused: "warn" };

function PositionCell({ p }) {
  if (!p) return <span className="text-slate-600">—</span>;
  if ((p.status || "").toUpperCase() === "OPEN") return <span className="text-[11px] text-bull">OPEN · {p.shares} sh</span>;
  return (
    <span className={`font-mono text-[12px] tabular-nums ${changeColor(p.net_pnl)}`} title={p.exit_reason || ""}>
      ₹{fmtNum(p.net_pnl, 0)} <span className="text-[10px] text-slate-500">{p.exit_reason || "closed"}</span>
    </span>
  );
}

export default function Intraday() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["intraday"], queryFn: endpoints.intraday });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const cands = data.candidates || [];
  const bought = cands.filter((c) => c.decision === "BOUGHT").length;
  const nifty = data.nifty_ret === null || data.nifty_ret === undefined ? null : 100 * data.nifty_ret;
  const decisionNote = data.stale && data.decision_date ? ` · last decision was on ${data.decision_date}` : "";

  return (
    <div className="p-4 min-h-full" data-testid="intraday-page">
      <PageHeader title="Intraday (retired) · Selective Strength" subtitle={`${data.message || ""}${decisionNote}`} />
      <RetiredBanner>Retired 2026-11: intraday v2 book closed, no new entries. History only.</RetiredBanner>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label="Status" value={(data.status || "—").replace("_", " ")} tone={STATUS_TONE[data.status] || "default"} />
        <Metric label="NIFTY at 10:30" value={nifty === null ? "—" : fmtPct(nifty)} tone={nifty === null ? "default" : nifty > 0 ? "bull" : "bear"} />
        <Metric label="Qualified" value={cands.length} tone="cyan" />
        <Metric label="Bought" value={bought} tone="bull" />
      </div>

      <Panel title="Last 10:30 decision" className="p-0" testId="intraday-table">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse min-w-[900px]">
            <thead>
              <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                <th className="px-3 py-2 text-left font-medium">Symbol</th>
                <th className="px-3 py-2 text-left font-medium">Decision</th>
                <th className="px-3 py-2 text-right font-medium">RS vs NIFTY</th>
                <th className="px-3 py-2 text-right font-medium">Day %</th>
                <th className="px-3 py-2 text-right font-medium">RVOL</th>
                <th className="px-3 py-2 text-right font-medium">10:25 close</th>
                <th className="px-3 py-2 text-right font-medium">Price</th>
                <th className="px-3 py-2 text-right font-medium">Entry</th>
                <th className="px-3 py-2 text-right font-medium">Stop</th>
                <th className="px-3 py-2 text-left font-medium">Position</th>
              </tr>
            </thead>
            <tbody>
              {cands.length === 0 && (
                <tr><td colSpan={10} className="px-3 py-6 text-center text-[12px] text-slate-500">No names qualified yet — the decision runs once, at 10:30.</td></tr>
              )}
              {cands.map((c) => (
                <tr key={c.symbol} onClick={() => navigate(`/stock/${c.symbol}`)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                  <td className="px-3 py-2 text-left">
                    <div className="font-mono text-[13px] text-white font-medium">{c.symbol}</div>
                    <div className="text-[10px] text-slate-500">{c.rank ? `#${c.rank} · ` : ""}{c.setup}</div>
                  </td>
                  <td className="px-3 py-2 text-left">
                    <span className={`text-[10px] tracking-[0.08em] font-medium px-1.5 py-0.5 rounded-sm border ${decisionTone(c.decision)}`}>{c.decision}</span>
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[13px] accent-cyan tabular-nums">{c.rs == null ? "—" : fmtPct(100 * c.rs)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{c.ret == null ? "—" : fmtPct(100 * c.ret)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{c.rvol == null ? "—" : `${fmtNum(c.rvol, 1)}×`}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(c.close_1025)}</td>
                  <td className="px-3 py-2 text-right text-slate-200 text-[12px]"><LivePrice symbol={c.symbol} /></td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(c.position?.entry_price)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{fmtNum(c.position?.stop_loss)}</td>
                  <td className="px-3 py-2 text-left"><PositionCell p={c.position} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <p className="text-[11px] text-slate-500 mt-3">
        Rules: {data.rules || "—"}. Universe {data.universe?.size ?? 0} names ({data.universe?.date || "not built"}).
        Paper trading only — an experiment under a forward test, not a proven edge.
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
