import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR, timeAgo } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { ShieldCheck, ShieldAlert, RefreshCw } from "lucide-react";
import { LivePrice } from "../components/LivePrice";

// "Overview"/"Positions"/"Intraday" show the retired swing & intraday books (history only)
// ai_assisted: true — declutter: active books up front, retired swing/intraday views behind "Archive".
const ACTIVE_TABS = ["P5 Strategy", "Options"];
export default function PaperTrading() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const initialTab = (() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return ACTIVE_TABS.includes(t) ? t : "P5 Strategy";
  })();
  const [tab, setTab] = useState(initialTab);

  const { data: ovData, refetch: refetchOv } = useQuery({
    queryKey: ["paperOverview"],
    queryFn: endpoints.paperOverview,
    refetchInterval: 60000,
  });
  const { data: signals, refetch: refetchSignals } = useQuery({
    queryKey: ["paperSignals"],
    queryFn: endpoints.paperSignals,
    refetchInterval: 60000,
  });
  const { data: ks, refetch: refetchKs } = useQuery({ queryKey: ["killswitch"], queryFn: endpoints.killswitch });
  const { data: p5 } = useQuery({ queryKey: ["paper-p5"], queryFn: endpoints.paperP5, refetchInterval: 20000 }); // 20s: live LTP on P5 holdings (2026-12-02)
  const { data: opt, refetch: refetchOpt } = useQuery({
    queryKey: ["paperOptions"],
    queryFn: endpoints.paperOptions,
    refetchInterval: 60000,
  });
  const { data: sl, refetch: refetchSl } = useQuery({
    queryKey: ["selfLearningAgents"],
    queryFn: endpoints.selfLearningAgents,
    enabled: tab === "Risk & Learning",
    refetchInterval: 300000,
  });
  const { data: research, refetch: refetchResearch } = useQuery({
    queryKey: ["selfLearningResearch"],
    queryFn: endpoints.selfLearningResearch,
    enabled: tab === "Risk & Learning",
    refetchInterval: 300000,
  });
  const [refreshing, setRefreshing] = useState(false);
  const [lastRefreshed, setLastRefreshed] = useState(null);
  const toggle = useMutation({
    mutationFn: () => endpoints.killswitchToggle({ reason: "manual toggle from terminal" }),
    onSuccess: (next) => {
      qc.setQueryData(["killswitch"], next);
      qc.invalidateQueries({ queryKey: ["paperOverview"] });
    },
  });

  // P5/Options never wait on the slow retired-swing overview (review fix #8). ai_assisted: true
  const ov = ovData || {};

  const ksActive = ks ? ks.active : ov.kill_switch;
  const ksReason = (ks && ks.reason) || ov.kill_switch_reason || "";
  const hasBench = ov.benchmark_return_pct != null;
  const alpha = hasBench ? ov.return_pct - ov.benchmark_return_pct : ov.alpha_pct;
  const positions = ov.open_positions || [];
  const deployed = ov.equity_value != null
    ? ov.equity_value
    : Math.max(0, (ov.current_value || 0) - (ov.cash || 0));
  const deployPct = ov.current_value ? Math.round((deployed / ov.current_value) * 100) : 0;
  const cashPct = Math.max(0, 100 - deployPct);

  const refresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await Promise.all([refetchOv(), refetchSignals(), refetchKs(), refetchOpt(), ...(tab === "Risk & Learning" ? [refetchSl(), refetchResearch()] : [])]);
      setLastRefreshed(new Date());
    } catch (e) {
      console.error("paper refresh failed", e);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="p-4 min-h-full" data-testid="paper-page">
      <PageHeader
        title="Paper Trading"
        subtitle="Simulated books · P5 (momentum + condor) and options"
        action={
          <div className="flex items-center gap-2">
            <span
              className="hidden sm:flex items-center gap-1.5 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[10px] font-mono uppercase tracking-wider text-slate-400"
              title="Where mark prices come from. Angel One is used intraday when the market is open and a broker key is configured; otherwise last EOD close."
            >
              <span className={ov.is_live ? "text-bull" : "text-slate-500"}>●</span>
              {ov.price_source || "EOD Snapshot"}
            </span>
            <button
              onClick={refresh}
              disabled={refreshing}
              title={lastRefreshed ? `Last refreshed ${lastRefreshed.toLocaleTimeString()}` : "Refresh paper data"}
              className={`flex items-center gap-1.5 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[11px] text-slate-300 transition-colors ${refreshing ? "opacity-60 cursor-wait" : "hover:bg-[var(--bg-elevated)]"}`}
              data-testid="paper-refresh"
            >
              <RefreshCw size={12} className={refreshing ? "animate-spin" : ""} /> {refreshing ? "Refreshing…" : "Refresh"}
            </button>
            {lastRefreshed && !refreshing && (
              <span className="hidden md:inline text-[10px] text-slate-500 font-mono" data-testid="paper-refresh-time">
                {lastRefreshed.toLocaleTimeString()}
              </span>
            )}
            <button
              onClick={() => toggle.mutate()}
              disabled={toggle.isPending}
              title={ksActive ? `Trading halted${ksReason ? " · " + ksReason : ""} — click to release` : "Trading armed — click to engage kill-switch"}
              className={`flex items-center gap-2 px-3 h-8 border rounded-sm text-[11px] font-medium uppercase tracking-wider transition-colors ${
                ksActive ? "decision-nogo" : "decision-go"
              } ${toggle.isPending ? "opacity-60 cursor-wait" : "cursor-pointer hover:brightness-125"}`}
              data-testid="kill-switch"
            >
              {ksActive ? <ShieldAlert size={13} /> : <ShieldCheck size={13} />}
              Kill-switch {ksActive ? "Engaged" : "Off"}
            </button>
          </div>
        }
      />



      {/* Sub-tab bar */}
      <div className="flex items-center gap-1 mb-4 border-b border-white/[0.08] overflow-x-auto" data-testid="paper-subtabs">
        {ACTIVE_TABS.map((t) => (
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

      {tab === "P5 Strategy" && <P5Tab p5={p5} />}
      {tab === "Options" && <OptionsTab opt={opt} />}
    </div>
  );
}

/* ───────────────────────── Options analytics helpers ───────────────────────── */
// All derived client-side from opt.closed_trades — no backend change needed.
function computeOptionsPerf(closed) {
  const n = closed.length;
  const empty = {
    winRate: null, profitFactor: null, avgWin: null, avgLoss: null,
    grossProfit: 0, grossLoss: 0, chargesTotal: 0, chargesLeakPct: null,
    streak: 0, streakKind: null, equityCurve: [],
  };
  if (!n) return empty;

  const sorted = [...closed].sort((a, b) => new Date(a.exit_date || 0) - new Date(b.exit_date || 0));
  let grossProfit = 0, grossLoss = 0, chargesTotal = 0, wins = 0, losses = 0;
  let winSum = 0, lossSum = 0;
  let cumulative = 0;
  const equityCurve = [];

  sorted.forEach((t) => {
    const net = t.net_pnl ?? 0;
    const gross = t.gross_pnl ?? net;
    chargesTotal += t.charges_total ?? 0;
    if (gross >= 0) grossProfit += gross; else grossLoss += Math.abs(gross);
    if (net >= 0) { wins += 1; winSum += net; } else { losses += 1; lossSum += Math.abs(net); }
    cumulative += net;
    equityCurve.push({ date: t.exit_date || "", cumulative: Math.round(cumulative) });
  });

  // current streak: consecutive W/L counting back from most recent close
  let streak = 0, streakKind = null;
  for (let i = sorted.length - 1; i >= 0; i--) {
    const isWin = (sorted[i].net_pnl ?? 0) >= 0;
    const kind = isWin ? "W" : "L";
    if (streakKind === null) { streakKind = kind; streak = 1; }
    else if (kind === streakKind) streak += 1;
    else break;
  }

  return {
    winRate: n ? (wins / n) * 100 : null,
    profitFactor: grossLoss > 0 ? grossProfit / grossLoss : (grossProfit > 0 ? Infinity : null),
    avgWin: wins ? winSum / wins : null,
    avgLoss: losses ? lossSum / losses : null,
    grossProfit, grossLoss, chargesTotal,
    chargesLeakPct: grossProfit + grossLoss > 0 ? (chargesTotal / (grossProfit + grossLoss)) * 100 : null,
    streak, streakKind,
    equityCurve,
  };
}

function OptionsEquityCurve({ equityCurve }) {
  if (!equityCurve.length) return null;
  return (
    <Panel title="Equity Curve · Options Book" testId="opt-equity-curve">
      <div className="h-52">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={equityCurve} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="optEquityFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22c55e" stopOpacity={0.35} />
                <stop offset="100%" stopColor="#22c55e" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" vertical={false} />
            <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#64748b" }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fontSize: 10, fill: "#64748b" }} axisLine={false} tickLine={false} width={56}
                   tickFormatter={(v) => fmtINR(v, { compact: true })} />
            <Tooltip
              contentStyle={{ background: "#0a0a0a", border: "1px solid rgba(255,255,255,0.1)", fontSize: 11 }}
              formatter={(v) => [fmtINR(v, { compact: true }), "Cumulative net P&L"]}
            />
            <Area type="monotone" dataKey="cumulative" stroke="#22c55e" strokeWidth={1.5} fill="url(#optEquityFill)" />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}

/* ─────────────────────────── Options ─────────────────────────── */
function OptionsTab({ opt }) {
  if (!opt) return <div className="p-4"><div className="h-64 terminal-panel animate-pulse" /></div>;
  const positions = opt.positions || [];
  const closed = opt.closed_trades || [];
  const strat = (s) => String(s || "").replace(/_/g, " ");
  const perf = computeOptionsPerf(closed);
  return (
    <div className="space-y-4" data-testid="options-tab">
      {/* KPI strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-px bg-white/[0.06] border border-white/[0.08]">
        <Stat label="Capital" value={fmtINR(opt.initial_capital, { compact: true })} tone="default" testId="opt-stat-capital" />
        <Stat label="Cash" value={fmtINR(opt.cash, { compact: true })} tone="bull" testId="opt-stat-cash" />
        <Stat label="Open" value={opt.open_positions ?? 0} tone="cyan" testId="opt-stat-open" />
        <Stat label="Cost Basis" value={fmtINR(opt.cost_basis, { compact: true })} tone="default" testId="opt-stat-cost" />
        <Stat label="Unrealized" value={fmtINR(opt.unrealized_pnl, { compact: true, sign: true })} tone={(opt.unrealized_pnl ?? 0) >= 0 ? "bull" : "bear"} sub={opt.marked_to_market ? "MTM" : "at cost"} testId="opt-stat-unreal" />
        <Stat label="Realized" value={fmtINR(opt.realized_pnl, { compact: true, sign: true })} tone={(opt.realized_pnl ?? 0) >= 0 ? "bull" : "bear"} testId="opt-stat-real" />
        <Stat label="Total Value" value={fmtINR(opt.total_value, { compact: true })} tone="default" testId="opt-stat-total" />
        <Stat label="Return" value={fmtPct(opt.return_pct)} tone={(opt.return_pct ?? 0) >= 0 ? "bull" : "bear"} testId="opt-stat-return" />
      </div>

      {/* Performance KPI strip — win rate / profit factor / streak / charges leak  */}
      <details data-testid="opt-more-stats">
      <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300 select-none">More stats</summary>
      <div className="mt-2 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-px bg-white/[0.06] border border-white/[0.08]">
        <Stat label="Win Rate" value={perf.winRate != null ? fmtPct(perf.winRate) : "—"} tone={perf.winRate >= 50 ? "bull" : "bear"} testId="opt-stat-winrate" />
        <Stat label="Profit Factor" value={perf.profitFactor != null ? (perf.profitFactor === Infinity ? "∞" : fmtNum(perf.profitFactor)) : "—"} tone={perf.profitFactor >= 1 ? "bull" : "bear"} testId="opt-stat-pf" />
        <Stat label="Avg Win / Loss" value={`${perf.avgWin != null ? fmtINR(perf.avgWin, { compact: true }) : "—"} / ${perf.avgLoss != null ? fmtINR(-perf.avgLoss, { compact: true }) : "—"}`} tone="default" testId="opt-stat-avgwl" />
        <Stat label="Current Streak" value={perf.streak ? `${perf.streak} ${perf.streakKind === "W" ? "wins" : "losses"}` : "—"} tone={perf.streakKind === "W" ? "bull" : perf.streakKind === "L" ? "bear" : "default"} testId="opt-stat-streak" />
        <Stat label="Charges Leak" value={perf.chargesLeakPct != null ? fmtPct(perf.chargesLeakPct) : "—"} sub={fmtINR(perf.chargesTotal, { compact: true }) + " paid"} tone={perf.chargesLeakPct > 15 ? "bear" : "default"} testId="opt-stat-charges" />
        <Stat label="Closed Trades" value={closed.length} tone="cyan" testId="opt-stat-closedn" />
      </div>
      </details>

      <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono uppercase tracking-wider text-slate-500" data-testid="opt-source">
        <span className={opt.is_live ? "text-bull" : "text-slate-500"}>●</span>
        <span>{opt.price_source || "Book · cost basis"}</span>
        <span className="text-slate-600">·</span>
        <span>Isolated ₹2,00,000 paper book — net P&amp;L includes charges</span>
      </div>

      <OptionsEquityCurve equityCurve={perf.equityCurve} />

      <Panel title={`Open Option Positions · ${positions.length}`} testId="opt-positions" className="p-0">
        {positions.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[860px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Strategy</Th><Th left>Underlying</Th><Th left>Expiry</Th><Th left>Legs</Th><Th>Lots</Th><Th>Debit</Th><Th>Max Loss</Th><Th>Max Profit</Th><Th left>Entry</Th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <tr key={p.id} data-testid={`opt-position-${p.id}`} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors">
                    <td className="px-3 py-2 text-left font-mono text-[12px] text-white font-medium">{strat(p.strategy)}</td>
                    <td className="px-3 py-2 text-left font-mono text-[12px] text-slate-200">{p.underlying}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{p.expiry}</td>
                    <td className="px-3 py-2 text-left font-mono text-[11px] text-slate-300 whitespace-nowrap">{p.legs_label || "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{p.lots ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtINR(p.net_debit_total, { compact: true })}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{p.max_loss != null ? fmtINR(p.max_loss, { compact: true }) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bull tabular-nums">{p.max_profit != null ? fmtINR(p.max_profit, { compact: true }) : "—"}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{p.entry_date || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="🧩" title="No open option positions" sub="Debit-spread signals that pass the debit-only rules open strategies here." /></div>
        )}
      </Panel>

      <Panel title={`Closed Option Trades · ${closed.length}`} testId="opt-closed" className="p-0">
        {closed.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[860px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Strategy</Th><Th left>Underlying</Th><Th left>Expiry</Th><Th left>Entry</Th><Th left>Exit</Th><Th>Gross</Th><Th>Charges</Th><Th>Net P&L</Th><Th>P&L%</Th><Th left>Reason</Th>
                </tr>
              </thead>
              <tbody>
                {closed.map((c) => (
                  <tr key={c.id} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors">
                    <td className="px-3 py-2 text-left font-mono text-[12px] text-white font-medium">{strat(c.strategy)}</td>
                    <td className="px-3 py-2 text-left font-mono text-[12px] text-slate-200">{c.underlying}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{c.expiry}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{c.entry_date || "—"}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{c.exit_date || "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${(c.gross_pnl ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{c.gross_pnl != null ? fmtINR(c.gross_pnl, { compact: true, sign: true }) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{c.charges_total != null ? fmtINR(c.charges_total, { compact: true }) : "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${(c.net_pnl ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{c.net_pnl != null ? fmtINR(c.net_pnl, { compact: true, sign: true }) : "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${(c.pnl_pct ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{c.pnl_pct != null ? fmtPct(c.pnl_pct) : "—"}</td>
                    <td className="px-3 py-2 text-left text-[10px] uppercase tracking-wide text-slate-500">{c.exit_reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="📗" title="No closed option trades yet" sub="Squared-off strategies appear here with net P&L after charges." /></div>
        )}
      </Panel>
    </div>
  );
}

/* ─────────────────────────── shared bits ─────────────────────────── */
const Stat = ({ label, value, tone, testId, sub }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", cyan: "accent-cyan" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4" data-testid={testId}>
      <div className="text-[10px] tracking-[0.16em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-lg font-semibold tabular-nums ${toneCls}`}>{value}</div>
      {sub ? <div className="font-mono text-[10px] text-slate-500 mt-1">{sub}</div> : null}
    </div>
  );
};

const Th = ({ children, left }) => (
  <th className={`px-3 py-2 font-medium ${left ? "text-left" : "text-right"}`}>{children}</th>
);

const Empty = ({ icon, title, sub }) => (
  <div className="flex flex-col items-center justify-center py-8 text-center">
    <div className="text-2xl mb-2 opacity-60">{icon}</div>
    <div className="text-[13px] text-slate-300 font-medium">{title}</div>
    {sub ? <div className="text-[11px] text-slate-500 mt-1 max-w-xs">{sub}</div> : null}
  </div>
);

// ── P5 portfolio tab (2026-11-05) — monthly momentum + BANKNIFTY VRP condor. ai_assisted: true
function P5Tab({ p5 }) {
  if (!p5) return <div className="p-4"><div className="h-64 terminal-panel animate-pulse" /></div>;
  if (p5.source !== "live") return <div className="p-4 text-slate-400 text-sm">P5 ledgers unavailable.</div>;
  const m = p5.momentum || {}, c = p5.condor || {}, bt = p5.backtest || {};
  const tone = (v) => ((v ?? 0) >= 0 ? "bull" : "bear");
  const th = "px-3 py-2 text-left font-normal text-slate-500 uppercase tracking-wider text-[10px]";
  const td = "px-3 py-1.5 font-mono text-xs text-slate-200";
  return (
    <div className="space-y-4" data-testid="p5-tab">
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-px bg-white/[0.06] border border-white/[0.08]">
        <Stat label="Capital" value={fmtINR(p5.capital, { compact: true })} tone="default" testId="p5-capital" />
        <Stat label="Value" value={fmtINR(p5.value, { compact: true })} tone="default" sub={p5.condor?.open_unmarked ? "stocks at last close · open condor not marked" : "stocks at last close"} testId="p5-value" />
        <Stat label="P&L" value={fmtINR(p5.pnl, { compact: true, sign: true })} tone={tone(p5.pnl)} testId="p5-pnl" />
        <Stat label="Momentum" value={m.regime || "—"} tone={m.regime === "RISK_ON" ? "bull" : "amber"} sub={`${(m.holdings || []).length} stocks · cash ${fmtINR(m.cash, { compact: true })}`} testId="p5-mom" />
        <Stat label="Condor sleeve" value={fmtINR(c.sleeve, { compact: true })} tone="cyan" sub={`${(c.open || []).length} open`} testId="p5-condor" />
        <Stat label="Condor trades" value={`${c.wins ?? 0}/${c.trades ?? 0} won`} tone={tone(c.net)} sub={fmtINR(c.net, { compact: true, sign: true })} testId="p5-ctrades" />
      </div>

      {/* What happens next — plain-language status per sleeve. ai_assisted: true */}
      {(p5.next_steps || []).length > 0 && (
        <Panel title="What happens next" testId="p5-next">
          <div className="grid md:grid-cols-3 gap-3">
            {p5.next_steps.map((n) => (
              <div key={n.book} className="border border-white/[0.08] p-3">
                <div className="text-[11px] uppercase tracking-wider text-slate-500 mb-1">{n.book}</div>
                <div className="text-xs text-slate-200 mb-1">{n.now}</div>
                <div className="text-xs accent-cyan">{n.next}</div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <Panel title="How P5 works" testId="p5-rules">
        <ul className="text-xs text-slate-300 space-y-1 list-disc pl-5">
          <li><b>Momentum (₹2L)</b>: first week of each month buy the 10 F&amp;O stocks with the best 12-month return (~₹20k each); all cash (6% liquid yield) when NIFTY is below its 200-day average.</li>
          <li><b>BANKNIFTY condor (₹2L)</b>: sell a monthly iron condor 2–8 days before expiry only when IV − realised vol ≥ 5 pts; momentum's idle cash is extra margin in cash months.</li>
          <li>Backtest {bt.window}: ₹{fmtNum(bt.start / 1e5)}L → ₹{fmtNum(bt.end / 1e5)}L ({bt.cagr_pct}%/yr), {bt.win_pct}% trades won, {bt.losing_months} losing months, max drawdown {bt.max_dd_pct}%. Realistic: {bt.expected_forward}.</li>
        </ul>
      </Panel>

      <div className="grid lg:grid-cols-2 gap-4">
        <Panel title={`Momentum holdings · ${(m.holdings || []).length}`} className="p-0" testId="p5-holdings">
          {(m.holdings || []).length ? (
            <table className="w-full"><thead><tr><th className={th}>Symbol</th><th className={th}>Shares</th><th className={th}>Entry</th><th className={th}>LTP</th><th className={th}>P&amp;L</th><th className={th}>Since</th></tr></thead>
              <tbody>{m.holdings.map((h) => (<tr key={h.symbol} className="border-t border-white/[0.04]"><td className={td}>{h.symbol}{h.frozen ? " (frozen)" : ""}</td><td className={td}>{fmtNum(h.shares, 0)}</td><td className={td}>{fmtNum(h.entry_price)}</td><td className={`${td} ${h.ltp == null ? "" : h.ltp >= h.entry_price ? "text-bull" : "text-bear"}`} title={h.live ? "live LTP" : "last close (no live price)"}>{h.ltp != null ? fmtNum(h.ltp) : "—"}{h.live ? <span className="ml-1 text-[9px] text-bull">●</span> : null}</td><td className={`${td} ${h.pnl == null ? "" : h.pnl >= 0 ? "text-bull" : "text-bear"}`}>{h.pnl != null ? `${fmtINR(h.pnl)} (${(((h.ltp / h.entry_price) - 1) * 100).toFixed(1)}%)` : "—"}</td><td className={td}>{h.entry_date}</td></tr>))}</tbody></table>
          ) : <div className="p-4 text-xs text-slate-400">In cash — NIFTY below its 200-day average at the last rebalance.</div>}
        </Panel>
        <Panel title="Momentum rebalances" className="p-0" testId="p5-rebal">
          {(m.rebalances || []).length ? (
            <table className="w-full"><thead><tr><th className={th}>Month</th><th className={th}>Regime</th><th className={th}>NIFTY / 200d</th><th className={th}>Equity</th></tr></thead>
              <tbody>{m.rebalances.map((r) => (<tr key={r.month} className="border-t border-white/[0.04]"><td className={td}>{r.month}</td><td className={td}>{r.regime}</td><td className={td}>{fmtNum(r.nifty, 0)} / {fmtNum(r.nifty_ma, 0)}</td><td className={td}>{fmtINR(r.equity, { compact: true })}</td></tr>))}</tbody></table>
          ) : <div className="p-4 text-xs text-slate-400">No rebalance yet.</div>}
        </Panel>
      </div>

      <Panel title={`Condors · ${(c.open || []).length} open · ${c.trades ?? 0} closed`} className="p-0" testId="p5-condors">
        {[...(c.open || []), ...(c.closed || [])].length ? (
          <table className="w-full"><thead><tr><th className={th}>Expiry</th><th className={th}>Status</th><th className={th}>Lots</th><th className={th}>Credit</th><th className={th}>Max loss</th><th className={th}>VRP</th><th className={th}>Net</th><th className={th}>Exit</th></tr></thead>
            <tbody>{[...(c.open || []), ...(c.closed || [])].map((p) => (<tr key={p.id} className="border-t border-white/[0.04]"><td className={td}>{p.underlying} {p.expiry}</td><td className={td}>{p.status}</td><td className={td}>{p.lots}</td><td className={td}>{fmtINR(p.net_credit * p.units)}</td><td className={td}>{fmtINR(p.max_loss)}</td><td className={td}>{p.vrp != null ? fmtNum(100 * p.vrp, 1) : "—"}</td><td className={`${td} ${(p.net ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{p.net != null ? fmtINR(p.net, { sign: true }) : "open"}</td><td className={td}>{p.exit_reason || "—"}</td></tr>))}</tbody></table>
        ) : <div className="p-4 text-xs text-slate-400">No condor yet — waits for an expiry 2–8 days out with IV − RV ≥ 5 pts.</div>}
      </Panel>

      <Panel title="Condor entry checks (latest)" className="p-0" testId="p5-signals">
        <table className="w-full"><thead><tr><th className={th}>Time</th><th className={th}>Expiry</th><th className={th}>DTE</th><th className={th}>IV</th><th className={th}>RV</th><th className={th}>VRP</th><th className={th}>Decision</th></tr></thead>
          <tbody>{(c.signals || []).length === 0 && (<tr><td colSpan={7} className={td}>No checks yet</td></tr>)}{(c.signals || []).slice(0, 10).map((s, i) => (<tr key={i} className="border-t border-white/[0.04]"><td className={td}>{s.ts}</td><td className={td}>{s.expiry || "—"}</td><td className={td}>{s.dte ?? "—"}</td><td className={td}>{s.iv != null ? fmtNum(100 * s.iv, 1) : "—"}</td><td className={td}>{s.rv != null ? fmtNum(100 * s.rv, 1) : "—"}</td><td className={td}>{s.vrp != null ? fmtNum(100 * s.vrp, 1) : "—"}</td><td className={td}>{s.decision}</td></tr>))}</tbody></table>
      </Panel>

        {/* Index dip-buying sleeve (added 2026-11-06, separate Rs2L paper book). ai_assisted: true */}
      {p5.index_dip && (
        <Panel title={`NIFTY dip-buying · ₹${fmtNum((p5.index_dip.value || 0) / 1e5)}L · ${(p5.index_dip.open || []).length ? "IN TRADE" : "waiting"}`} className="p-0" testId="p5-dip">
          <div className="px-3 py-2 text-xs text-slate-400">Buys NIFTY (ETF-style) when RSI(2) &lt; 5 and NIFTY is above its 200-day average; sells on a close above the 5-day average or after 10 days. Backtest: few trades (~5/yr), ~69% won, small profit — experimental.</div>
          <table className="w-full"><thead><tr>{["Day", "NIFTY", "RSI(2)", "200d", "Decision"].map((h) => <th key={h} className="px-3 py-2 text-left font-normal text-slate-500 uppercase tracking-wider text-[10px]">{h}</th>)}</tr></thead>
            <tbody>{(p5.index_dip.signals || []).map((r) => (<tr key={r.day} className="border-t border-white/[0.04]">{[r.day, fmtNum(r.close, 0), fmtNum(r.rsi2, 1), fmtNum(r.ma200, 0), r.decision].map((v, i) => <td key={i} className="px-3 py-1.5 font-mono text-xs text-slate-200">{v}</td>)}</tr>))}</tbody></table>
          {(p5.index_dip.closed || []).length > 0 && <div className="px-3 py-2 text-xs text-slate-300">Closed: {p5.index_dip.closed.length} trades · net {fmtINR(p5.index_dip.net, { sign: true })}</div>}
        </Panel>
      )}

    </div>
  );
}
