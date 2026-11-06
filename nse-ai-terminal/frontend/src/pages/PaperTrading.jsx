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

const statusTone = {
  ENTERED: "text-bull",
  EXECUTED: "text-bull",
  SKIPPED: "text-slate-400",
  STOPPED_OUT: "text-bear",
};

// "Overview"/"Positions"/"Intraday" show the retired swing & intraday books (history only)
const SUBTABS = ["P5 Strategy", "Overview", "Positions", "Intraday", "Options", "Signals", "Analytics", "Risk & Learning", "Rotation"];
// ai_assisted: true — declutter: active books up front, retired swing/intraday views behind "Archive".
const ACTIVE_TABS = ["P5 Strategy", "Options"];
const ARCHIVE_TABS = ["Overview", "Positions", "Intraday", "Signals", "Analytics", "Risk & Learning", "Rotation"];
const SWING_HERO_TABS = ["Overview", "Positions", "Analytics", "Signals", "Rotation"];
const ARCHIVE_NOTES = {
  Signals: "Swing entries off — signal feed kept for reference",
  Rotation: "Ranks old swing positions; no new entries",
};

// ai_assisted: true
function RetiredBanner({ note }) {
  return (
    <div className="mb-4 border border-[var(--sem-amber)]/30 bg-[var(--sem-amber)]/5 text-[var(--sem-amber)] text-xs px-3 py-2" data-testid="retired-banner">
      {note || "Retired: entries off, history only."}
    </div>
  );
}

const heatTone = (h) =>
  ({ HOT: "text-bear", WARM: "text-amber-400", COOL: "text-bull" }[h] || "text-slate-300");

export default function PaperTrading() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const initialTab = (() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return SUBTABS.includes(t) ? t : "P5 Strategy";
  })();
  const [tab, setTab] = useState(initialTab);
  const [showArchive, setShowArchive] = useState(ARCHIVE_TABS.includes(initialTab));

  const { data: ov, refetch: refetchOv } = useQuery({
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
  const { data: p5 } = useQuery({ queryKey: ["paper-p5"], queryFn: endpoints.paperP5, refetchInterval: 60000 });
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

  if (!ov) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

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

      {/* Hero stats — retired swing book, only on archived swing tabs (ai_assisted: true) */}
      {SWING_HERO_TABS.includes(tab) && (<>
      <div className="text-[10px] text-slate-500 mb-1">Retired swing book · history only (3 open positions still exiting)</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Stat label="Equity" value={fmtINR(ov.current_value, { compact: true })} tone="default" testId="stat-equity" />
        <Stat label="Return" value={fmtPct(ov.return_pct)} tone={ov.return_pct >= 0 ? "bull" : "bear"} testId="stat-return" />
        <Stat label="Deployed" value={fmtINR(deployed, { compact: true })} sub={`${deployPct}% deployed`} tone="cyan" testId="stat-deployed" />
        <Stat label="Cash" value={fmtINR(ov.cash, { compact: true })} sub={`${cashPct}% free`} tone="bull" testId="stat-cash" />
        <Stat label="vs Nifty" value={alpha != null ? fmtPct(alpha) : "—"} tone={(alpha ?? 0) >= 0 ? "bull" : "bear"} testId="stat-alpha" />
        <Stat label="Win Rate" value={fmtPct(ov.win_rate_pct)} tone="default" testId="stat-winrate" />
        <Stat label="Profit Factor" value={fmtNum(ov.profit_factor)} tone="cyan" testId="stat-pf" />
        <Stat label="Max DD" value={fmtPct(ov.max_drawdown_pct)} tone="bear" testId="stat-dd" />
      </div>
      </>)}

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
        <button
          onClick={() => setShowArchive((v) => !v)}
          data-testid="subtab-archive-toggle"
          className="ml-2 px-2 py-2 text-[11px] text-slate-500 hover:text-slate-300 whitespace-nowrap"
        >
          {showArchive ? "Archive ▾" : "Archive ▸"}
        </button>
      </div>
      {showArchive && (
        <div className="flex items-center gap-1 -mt-3 mb-4 overflow-x-auto" data-testid="paper-archive-tabs">
          {ARCHIVE_TABS.map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              data-testid={`subtab-${t}`}
              className={`px-2 py-1 text-[11px] whitespace-nowrap rounded-sm transition-colors ${
                tab === t ? "bg-white/[0.06] text-slate-300" : "text-slate-500 hover:text-slate-300"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      )}

      {ARCHIVE_TABS.includes(tab) && <RetiredBanner note={ARCHIVE_NOTES[tab]} />}
      {tab === "P5 Strategy" && <P5Tab p5={p5} />}
      {tab === "Overview" && <OverviewTab ov={ov} />}
      {tab === "Positions" && <PositionsTab ov={ov} positions={positions} navigate={navigate} />}
      {tab === "Intraday" && <IntradayTab ov={ov} navigate={navigate} />}
      {tab === "Options" && <OptionsTab opt={opt} />}
      {tab === "Signals" && <SignalsTab ov={ov} signals={signals} />}
      {tab === "Analytics" && <AnalyticsTab ov={ov} />}
      {tab === "Risk & Learning" && <RiskTab ov={ov} sl={sl} research={research} />}
      {tab === "Rotation" && <RotationTab ov={ov} />}
    </div>
  );
}

/* ─────────────────────────── Overview ─────────────────────────── */
function OverviewTab({ ov }) {
  const monthly = Object.entries(ov.monthly || {}).sort(([a], [b]) => a.localeCompare(b));
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-8 space-y-4">
        <Panel title="Equity Curve" testId="equity-curve" action={<span className="font-mono text-[11px] text-slate-500">{ov.total_trades} trades · start {fmtINR(ov.starting_capital, { compact: true })}</span>}>
          {ov.equity_curve && ov.equity_curve.length >= 2 ? (
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={ov.equity_curve} margin={{ left: 4, right: 8, top: 4 }}>
                <defs>
                  <linearGradient id="eq" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#00e5cc" stopOpacity={0.24} />
                    <stop offset="100%" stopColor="#00e5cc" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
                <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} minTickGap={40} />
                <YAxis tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} width={54} tickFormatter={(v) => fmtNum(v / 1000, 0) + "K"} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ background: "#12161d", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 12 }} formatter={(v) => [fmtINR(v, { compact: true }), "Equity"]} />
                <Area type="monotone" dataKey="value" stroke="#00e5cc" strokeWidth={1.6} fill="url(#eq)" isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <Empty icon="📈" title="No equity history yet" sub="Curve builds after the first EOD snapshot." />
          )}
        </Panel>

        <Panel title="Performance" testId="perf-metrics">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06]">
            <Cell label="Avg R" value={ov.avg_r != null ? `${fmtNum(ov.avg_r)}R` : "—"} tone={(ov.avg_r ?? 0) >= 0 ? "bull" : "bear"} />
            <Cell label="Expectancy" value={ov.expectancy_r != null ? `${fmtNum(ov.expectancy_r)}R` : "—"} tone={(ov.expectancy_r ?? 0) >= 0 ? "bull" : "bear"} />
            <Cell label="Sharpe" value={ov.sharpe != null ? fmtNum(ov.sharpe) : "—"} />
            <Cell label="Sortino" value={ov.sortino != null ? fmtNum(ov.sortino) : "—"} />
            <Cell label="Gross Profit" value={fmtINR(ov.gross_profit || 0, { compact: true })} tone="bull" />
            <Cell label="Gross Loss" value={fmtINR(ov.gross_loss || 0, { compact: true })} tone="bear" />
            <Cell label="Avg Hold" value={ov.avg_hold_days != null ? `${fmtNum(ov.avg_hold_days)}d` : "—"} />
            <Cell label="Win / Loss Streak" value={`${ov.consecutive_wins ?? 0}W · ${ov.consecutive_losses ?? 0}L`} />
          </div>
        </Panel>
      </div>

      <div className="lg:col-span-4 space-y-4">
        <Panel title="Monthly Returns" testId="monthly-returns">
          {monthly.length ? (
            <div className="space-y-2">
              {monthly.map(([m, pct]) => (
                <div key={m} className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-slate-400 w-16">{m}</span>
                  <div className="flex-1 h-4 bg-white/[0.04] rounded-sm overflow-hidden relative">
                    <div
                      className={`h-full ${pct >= 0 ? "bg-bull/40" : "bg-bear/40"}`}
                      style={{ width: `${Math.min(Math.abs(pct) * 12, 100)}%` }}
                    />
                  </div>
                  <span className={`font-mono text-[11px] tabular-nums w-14 text-right ${pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(pct)}</span>
                </div>
              ))}
            </div>
          ) : (
            <Empty icon="📅" title="No monthly data yet" />
          )}
        </Panel>

        <Panel title="Best / Worst Trade" testId="best-worst">
          <div className="space-y-2">
            <TradeLine label="Best" trade={ov.best_trade} good />
            <TradeLine label="Worst" trade={ov.worst_trade} />
          </div>
        </Panel>
      </div>
    </div>
  );
}

/* ─────────────────────────── Positions ─────────────────────────── */
function PositionsTab({ ov, positions, navigate }) {
  const closed = ov.closed_trades || [];
  return (
    <div className="space-y-4">
      <Panel title={`Open Positions · ${positions.length}`} testId="positions-table" className="p-0">
        {positions.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[720px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Symbol</Th><Th left>Sector</Th><Th>Qty</Th><Th>Entry</Th><Th>LTP</Th><Th>Stop</Th><Th>Target</Th><Th>P&L</Th><Th>P&L%</Th><Th>Days</Th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <tr
                    key={p.symbol}
                    onClick={() => navigate(`/stock/${p.symbol}`)}
                    data-testid={`position-${p.symbol}`}
                    className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{p.symbol}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{p.sector || "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{p.qty}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(p.entry)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] tabular-nums"><LivePrice symbol={p.symbol} /></td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{p.stop != null ? fmtNum(p.stop) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bull tabular-nums">{p.target != null ? fmtNum(p.target) : "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${p.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(p.pnl, { compact: true, sign: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${p.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(p.pnl_pct)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{p.days_held ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="📋" title="No open paper positions" sub="No open swing positions (book retired)." /></div>
        )}
      </Panel>

      <Panel title={`Closed Trades · ${closed.length}`} testId="closed-trades" className="p-0">
        {closed.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[720px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Symbol</Th><Th>Exit</Th><Th>Entry</Th><Th>Exit ₹</Th><Th>Qty</Th><Th>P&L</Th><Th>P&L%</Th><Th>R</Th><Th>Days</Th><Th left>Reason</Th>
                </tr>
              </thead>
              <tbody>
                {closed.map((c, i) => (
                  <tr key={`${c.symbol}-${i}`} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors">
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{c.symbol}</td>
                    <td className="px-3 py-2 text-right text-[11px] text-slate-400">{c.exit_date}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(c.entry)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(c.exit)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{c.qty}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${c.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(c.pnl, { compact: true, sign: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${c.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(c.pnl_pct)}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${c.r_multiple >= 0 ? "text-bull" : "text-bear"}`}>{c.r_multiple != null ? `${fmtNum(c.r_multiple)}R` : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{c.hold_days ?? "—"}</td>
                    <td className="px-3 py-2 text-left text-[10px] uppercase tracking-wide text-slate-500">{c.exit_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="📒" title="No closed trades yet" sub="Exits will appear here." /></div>
        )}
      </Panel>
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

/* ─────────────────────────── Signals ─────────────────────────── */
function SignalsTab({ ov, signals }) {
  const acc = (ov.analytics && ov.analytics.signal_acc) || {};
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-4 space-y-4">
        <Panel title="Signal Accuracy" testId="signal-accuracy">
          <div className="grid grid-cols-2 gap-px bg-white/[0.06]">
            <Cell label="BUY Signals" value={acc.total_buy_signals ?? 0} />
            <Cell label="Executed" value={acc.executed ?? 0} tone="bull" />
            <Cell label="Skipped (rules)" value={acc.skipped_by_rules ?? 0} tone="default" />
            <Cell label="Accuracy" value={fmtPct(acc.signal_accuracy || 0)} tone="cyan" />
          </div>
          <p className="text-[10px] text-slate-500 mt-3 leading-relaxed">
            {acc.total_skip_signals != null
              ? `${acc.total_skip_signals.toLocaleString("en-IN")} total signals filtered by the entry rules to date.`
              : "Signals are filtered by the platform's entry rules."}
          </p>
        </Panel>
      </div>
      <div className="lg:col-span-8">
        <Panel title="Signal Feed" testId="signal-feed">
          {signals && signals.length ? (
            <ul className="space-y-px">
              {signals.map((s, i) => (
                <li
                  key={i}
                  className={`flex items-center gap-3 py-2 px-2 -mx-2 rounded-sm hover:bg-[var(--bg-elevated)] transition-colors ${i === 0 ? "signal-pulse" : ""}`}
                  data-testid={`signal-${s.symbol}`}
                >
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[13px] text-white font-medium">{s.symbol}</span>
                      <span className="font-mono text-[11px] text-slate-500">SCORE {s.score}</span>
                      {s.setup && s.setup !== "—" && <span className="text-[10px] text-slate-600 truncate hidden md:inline">{s.setup}</span>}
                    </div>
                    <div className="text-[10px] text-slate-600 mt-0.5 truncate">
                      {s.reason ? s.reason : timeAgo(s.timestamp)}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <span className={`font-mono text-[10px] uppercase tracking-wider ${statusTone[s.status] || "text-slate-400"}`}>
                      {String(s.status || "").replace("_", " ")}
                    </span>
                    {s.reason && <div className="text-[9px] text-slate-600 mt-0.5">{timeAgo(s.timestamp)}</div>}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon="📡" title="No signals today" sub="Weekend / market closed — new signals generate on trading days." />
          )}
        </Panel>
      </div>
    </div>
  );
}

/* ─────────────────────────── Analytics ─────────────────────────── */
function AnalyticsTab({ ov }) {
  const a = ov.analytics || {};
  const exits = a.exits_by_reason || [];
  const sectors = a.sectors || [];
  const setups = a.setups || [];
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <Panel title="Exit Breakdown" testId="exit-breakdown" className="p-0">
        <PerfTable
          rows={exits}
          cols={[
            { k: "reason", label: "Reason", left: true, fmt: (v) => v },
            { k: "count", label: "N" },
            { k: "pct", label: "%", fmt: (v) => fmtPct(v) },
            { k: "win_rate", label: "Win%", fmt: (v) => fmtPct(v) },
            { k: "total_pnl", label: "P&L", pnl: true, fmt: (v) => fmtINR(v, { compact: true, sign: true }) },
          ]}
          empty="No exit data yet"
        />
      </Panel>

      <Panel title="Sector Performance" testId="sector-perf" className="p-0">
        <PerfTable
          rows={sectors}
          cols={[
            { k: "sector", label: "Sector", left: true, fmt: (v) => v },
            { k: "trades", label: "N" },
            { k: "win_rate", label: "Win%", fmt: (v) => fmtPct(v) },
            { k: "avg_r", label: "Avg R", pnl: true, fmt: (v) => `${fmtNum(v)}R` },
            { k: "total_pnl", label: "P&L", pnl: true, fmt: (v) => fmtINR(v, { compact: true, sign: true }) },
          ]}
          empty="No sector data yet"
        />
      </Panel>

      <Panel title="Setup Performance" testId="setup-perf" className="p-0">
        <PerfTable
          rows={setups}
          cols={[
            { k: "setup", label: "Setup", left: true, fmt: (v) => v },
            { k: "trades", label: "N" },
            { k: "win_rate", label: "Win%", fmt: (v) => fmtPct(v) },
            { k: "avg_r", label: "Avg R", pnl: true, fmt: (v) => `${fmtNum(v)}R` },
            { k: "total_pnl", label: "P&L", pnl: true, fmt: (v) => fmtINR(v, { compact: true, sign: true }) },
          ]}
          empty="No setup data yet"
        />
      </Panel>

      <Panel title="P&L Split" testId="pnl-split">
        <div className="grid grid-cols-2 gap-px bg-white/[0.06]">
          <Cell label="Gross Profit" value={fmtINR(ov.gross_profit || 0, { compact: true })} tone="bull" />
          <Cell label="Gross Loss" value={fmtINR(ov.gross_loss || 0, { compact: true })} tone="bear" />
          <Cell label="Profit Factor" value={fmtNum(ov.profit_factor)} tone="cyan" />
          <Cell label="Wins / Losses" value={`${ov.wins ?? 0} / ${ov.losses ?? 0}`} />
        </div>
      </Panel>
    </div>
  );
}

/* ─────────────────────────── Risk & Learning ─────────────────────────── */
const VERDICT_META = {
  MATURING:          { cls: "bg-bull/15 text-bull border-bull/30",           note: "Evidence graduating out-of-sample" },
  LEARNING:          { cls: "bg-cyan-500/15 accent-cyan border-cyan-500/30", note: "Actionable & sample-backed — not yet proven out-of-sample" },
  OBSERVING:         { cls: "bg-white/[0.06] text-slate-300 border-white/10", note: "Gathering small-sample signals" },
  INSUFFICIENT_DATA: { cls: "bg-white/[0.06] text-slate-400 border-white/10", note: "Not enough closed trades to form a proposal yet" },
  DEGRADED:          { cls: "bg-bear/15 text-bear border-bear/30",           note: "An agent errored — digest is partial" },
};
const tierTone = (t) => ({ OBSERVED: "text-slate-400", SUGGESTIVE: "text-amber-400", REPEATED: "accent-cyan", ROBUST: "text-bull" }[t] || "text-slate-400");
const sevTone  = (s) => ({ INFO: "text-slate-400", WARN: "text-amber-400", CRIT: "text-bear" }[s] || "text-slate-400");
const domainLabel = (d) => ({ INTRADAY: "Intraday equity", OPTIONS: "Options" }[d] || d);
const TIERS = ["OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST"];

const FlowNode = ({ icon, title, sub, tone, dots }) => (
  <div className="flex-1 min-w-[104px] bg-[var(--bg-card)] border border-white/[0.08] rounded-sm px-2.5 py-2 text-center">
    <div className="text-base leading-none mb-1">{icon}</div>
    <div className={`text-[11px] font-semibold leading-tight ${tone === "bull" ? "text-bull" : tone === "cyan" ? "accent-cyan" : "text-white"}`}>{title}</div>
    <div className="text-[9px] text-slate-500 mt-0.5 leading-tight min-h-[11px]">{sub}</div>
    {dots && (
      <div className="flex items-center justify-center gap-1 mt-1">
        {dots.map((ok, i) => <span key={i} className={`w-1.5 h-1.5 rounded-full ${ok ? "bg-bull" : "bg-bear"}`} />)}
      </div>
    )}
  </div>
);
const FlowArrow = () => <span className="text-slate-600 text-sm shrink-0 self-center px-0.5">→</span>;

function BrainMap({ sl }) {
  if (!sl) {
    return <Panel title="Self-Learning Brain · Map" testId="brain-map"><div className="h-56 animate-pulse bg-white/[0.03] rounded-sm" /></Panel>;
  }
  const agents = sl.agents || [];
  const proposals = sl.proposals || [];
  const totals = sl.totals || {};
  const vm = VERDICT_META[sl.verdict] || VERDICT_META.OBSERVING;

  const tierAgg = { OBSERVED: 0, SUGGESTIVE: 0, REPEATED: 0, ROBUST: 0 };
  agents.forEach((a) => Object.entries(a.tiers || {}).forEach(([t, n]) => { tierAgg[t] = (tierAgg[t] || 0) + (n || 0); }));
  const bestTierIdx = proposals.reduce((m, p) => Math.max(m, TIERS.indexOf(p.evidence_tier)), -1);
  const okCount = agents.filter((a) => a.ok).length;

  return (
    <Panel
      title="Self-Learning Brain · Map"
      testId="brain-map"
      action={<span className="text-[10px] font-mono uppercase tracking-wider text-slate-500">{sl.source === "live" ? "● live" : "○ fallback"}</span>}
    >
      {/* Decision → learning pipeline */}
      <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mb-2">Pipeline · signal → learn → advise</div>
      <div className="flex flex-wrap items-stretch gap-1">
        <FlowNode icon="📡" title="Signals" sub="ICS + OI-wall confluence" />
        <FlowArrow />
        <FlowNode icon="📓" title="Paper books" sub="intraday + options" />
        <FlowArrow />
        <FlowNode icon="🤖" title={`${agents.length} Agents`} sub={`${okCount}/${agents.length} healthy`} dots={agents.map((a) => a.ok)} />
        <FlowArrow />
        <FlowNode icon="🧠" title="Coordinator" sub={<span className={`px-1.5 py-0.5 rounded-sm border text-[9px] font-semibold ${vm.cls}`}>{sl.verdict}</span>} tone="cyan" />
        <FlowArrow />
        <FlowNode icon="🛡️" title="Firewall" sub="recommend-only" tone="bull" />
        <FlowArrow />
        <FlowNode icon="🧑‍💻" title="You" sub="promote / reject" />
      </div>

      {/* Evidence maturity ladder */}
      <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mt-5 mb-2">Evidence maturity ladder · how conviction is earned</div>
      <div className="flex items-stretch">
        {TIERS.map((t, i) => {
          const n = tierAgg[t] || 0;
          const reached = i <= bestTierIdx;
          const isBest = i === bestTierIdx;
          return (
            <div key={t} className="flex items-center flex-1">
              <div className={`flex-1 rounded-sm border px-2 py-2 text-center transition-colors ${reached ? "border-white/20 bg-white/[0.04]" : "border-white/[0.06] opacity-45"} ${isBest ? "ring-1 ring-[var(--accent-cyan)]" : ""}`}>
                <div className={`text-[10px] font-semibold uppercase tracking-wide ${tierTone(t)}`}>{t}</div>
                <div className="text-[15px] font-mono tabular-nums text-slate-100 mt-0.5">{n}</div>
                {isBest && <div className="text-[8px] uppercase tracking-wide text-[var(--accent-cyan)] mt-0.5">◀ strongest now</div>}
              </div>
              {i < TIERS.length - 1 && <span className="text-slate-600 px-1 self-center">→</span>}
            </div>
          );
        })}
      </div>
      <div className="flex mt-1.5 gap-2">
        <div className="flex-1 text-center text-[9px] uppercase tracking-wide text-amber-400/80 border-t border-amber-500/30 pt-1">backtests · in-sample (capped at SUGGESTIVE)</div>
        <div className="flex-1 text-center text-[9px] uppercase tracking-wide text-bull/80 border-t border-bull/30 pt-1">forward-only · real repeating paper trades</div>
      </div>
      <p className="text-[10px] text-slate-500 leading-relaxed mt-3">
        A hypothesis climbs the ladder only as reality repeats it. In-sample backtests can never exceed
        <span className="text-amber-400"> SUGGESTIVE</span> — earning <span className="accent-cyan">REPEATED</span> /
        <span className="text-bull"> ROBUST</span> requires the edge to persist across fresh out-of-sample paper days
        (bootstrap CI clear of zero). The brain forms a judgment; the firewall stops it acting until a human promotes it.
      </p>
      <p className="text-[10px] text-slate-500 leading-relaxed mt-2">
        <span className="text-slate-400">Promotion statistics:</span> the interval is a Politis–Romano{" "}
        <span className="text-slate-400">stationary (block) bootstrap</span>, so serially-correlated P&amp;L
        cannot masquerade as independent evidence; it is <span className="text-slate-400">family-corrected</span>{" "}
        across every hypothesis scanned on the same book, and ROBUST additionally requires a
        <span className="text-slate-400"> minimum track record</span> that grows with the size of that family.
        All three can only ever <em>lower</em> a tier.
      </p>
    </Panel>
  );
}

function AgentsPanel({ sl }) {
  if (!sl) {
    return <Panel title="Self-Learning Agents" testId="agents-panel"><div className="h-40 animate-pulse bg-white/[0.03] rounded-sm" /></Panel>;
  }
  const agents = sl.agents || [];
  const proposals = sl.proposals || [];
  const meta = sl.meta || [];
  const totals = sl.totals || {};
  const okCount = agents.filter((a) => a.ok).length;
  const vm = VERDICT_META[sl.verdict] || VERDICT_META.OBSERVING;
  const asOf = sl.as_of ? new Date(sl.as_of) : null;

  return (
    <Panel
      title="Self-Learning Agents · Multi-Agent Brain"
      testId="agents-panel"
      className="p-0"
      action={
        <span className="text-[10px] font-mono uppercase tracking-wider text-slate-500">
          {sl.source === "live" ? "● live" : "○ fallback"}{asOf ? ` · ${asOf.toLocaleTimeString()}` : ""}
        </span>
      }
    >
      {/* Verdict + firewall header */}
      <div className="flex flex-wrap items-center gap-3 px-3 py-3 border-b border-white/[0.06]">
        <span className={`px-2.5 py-1 rounded-sm border text-[11px] font-semibold uppercase tracking-wider ${vm.cls}`} data-testid="agents-verdict">
          {sl.verdict || "—"}
        </span>
        <span className="text-[11px] text-slate-400">{vm.note}</span>
        <span className="ml-auto text-[10px] font-mono uppercase tracking-wider text-slate-500">
          {okCount}/{agents.length} agents · {totals.proposals ?? proposals.length} proposals
        </span>
      </div>

      {/* Per-agent status cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-px bg-white/[0.06]">
        {agents.map((a) => {
          const tiers = a.tiers || {};
          return (
            <div key={a.agent} className="bg-[var(--bg-card)] p-3" data-testid={`agent-card-${a.agent}`}>
              <div className="flex items-center justify-between">
                <span className="font-mono text-[13px] text-white font-medium">{domainLabel(a.domain)}</span>
                <span className={`text-[10px] uppercase tracking-wide ${a.ok ? "text-bull" : "text-bear"}`}>
                  {a.ok ? "● healthy" : "✕ degraded"}
                </span>
              </div>
              <div className="text-[10px] text-slate-500 mt-0.5">{a.source || "—"}</div>
              <div className="flex items-center gap-3 mt-2 text-[11px] font-mono tabular-nums">
                <span className="text-slate-300">{a.sample ?? "—"}<span className="text-slate-600 ml-1">{a.sample_label || ""}</span></span>
                <span className="text-slate-600">·</span>
                <span className="accent-cyan">{a.open_proposals ?? 0} open</span>
                {a.forward_observations != null && (
                  <>
                    <span className="text-slate-600">·</span>
                    <span className={a.forward_observations > 0 ? "text-bull" : "text-amber-400"}>{a.forward_observations} fwd obs</span>
                  </>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5 mt-2">
                {["OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST"].map((t) => (
                  (tiers[t] || 0) > 0 ? (
                    <span key={t} className={`text-[9px] font-mono uppercase tracking-wide px-1.5 py-0.5 rounded-sm bg-white/[0.04] ${tierTone(t)}`}>
                      {t.slice(0, 4)} {tiers[t]}
                    </span>
                  ) : null
                ))}
              </div>
              {!a.ok && a.errors && (
                <div className="text-[10px] text-bear mt-2 font-mono break-words">{typeof a.errors === "string" ? a.errors : JSON.stringify(a.errors)}</div>
              )}
            </div>
          );
        })}
      </div>

      {/* Ranked cross-domain proposals */}
      <div className="px-3 pt-3 pb-1 text-[10px] tracking-[0.14em] uppercase text-slate-500 border-t border-white/[0.06]">
        Ranked Proposals · cross-domain · recommend-only
      </div>
      {proposals.length ? (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse min-w-[820px]">
            <thead>
              <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                <Th left>Domain</Th><Th left>Tier</Th><Th left>Sev</Th><Th left>Proposal</Th><Th left>Param</Th><Th>n</Th>
              </tr>
            </thead>
            <tbody>
              {proposals.map((p, i) => (
                <tr key={`${p.domain}-${p.key}-${i}`} data-testid={`agent-proposal-${i}`} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors align-top">
                  <td className="px-3 py-2 text-left font-mono text-[11px] text-slate-300 whitespace-nowrap">{domainLabel(p.domain)}</td>
                  <td className={`px-3 py-2 text-left font-mono text-[11px] uppercase whitespace-nowrap ${tierTone(p.evidence_tier)}`}>
                    {p.evidence_tier}{p.forward ? " ↑" : ""}
                  </td>
                  <td className={`px-3 py-2 text-left font-mono text-[11px] uppercase ${sevTone(p.severity)}`}>{p.severity}</td>
                  <td className="px-3 py-2 text-left">
                    <div className="text-[12px] text-white">{p.title}</div>
                    {p.detail && <div className="text-[10px] text-slate-500 mt-0.5 max-w-[420px] leading-relaxed">{p.detail}</div>}
                    {p.in_sample_capped && <span className="text-[9px] text-amber-400/80 uppercase tracking-wide">in-sample capped</span>}
                  </td>
                  <td className="px-3 py-2 text-left font-mono text-[11px] text-slate-400 whitespace-nowrap">
                    {p.param ? <>{p.param}{p.current != null && <span className="text-slate-500"> {String(p.current)}→{String(p.suggested)}</span>}</> : "—"}
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[11px] text-slate-400 tabular-nums">{p.sample_size ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="p-6"><Empty icon="🧠" title="No proposals yet" sub="Agents surface ranked suggestions once the paper books accrue enough closed trades." /></div>
      )}

      {/* Reflection */}
      {meta.length > 0 && (
        <div className="px-3 py-3 border-t border-white/[0.06] space-y-1.5">
          <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500">Reflection</div>
          {meta.map((m, i) => (
            <div key={i} className="flex items-start gap-2 text-[11px] leading-relaxed">
              <span className={sevTone(m.severity)}>{m.severity === "CRIT" ? "✕" : m.severity === "WARN" ? "⚠" : "•"}</span>
              <span className="text-slate-300">{m.text}</span>
            </div>
          ))}
        </div>
      )}

      {/* Firewall */}
      <div className="px-3 py-2 border-t border-white/[0.06] flex items-start gap-2 bg-white/[0.02]">
        <ShieldCheck size={13} className="text-bull mt-0.5 shrink-0" />
        <span className="text-[10px] text-slate-500 leading-relaxed">
          {sl.firewall || "Recommend-only — no stored outcome auto-optimises any model, gate or position. Humans promote suggestions manually."}
        </span>
      </div>
    </Panel>
  );
}

const VERDICT_TONE = {
  PASS: "text-bull",
  WARN: "text-amber-400",
  UNAVAILABLE: "text-slate-500",
  FAIL: "text-bear",
};

const TIER_TONE = {
  OBSERVED: "text-slate-400",
  SUGGESTIVE: "text-amber-400",
  REPEATED: "text-cyan-400",
  ROBUST: "text-bull",
};

const TIER_LADDER = ["OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST"];

const ROT_TONE = {
  PRIORITISE: "text-bull",
  NORMAL: "text-slate-300",
  DEPRIORITISE: "text-amber-400",
  PAUSE_CANDIDATE: "text-bear",
};

function RegimeCoverageBanner({ cov }) {
  if (!cov || !cov.days) return null;
  const counts = cov.day_counts || {};
  const limited = cov.regime_limited;
  return (
    <div
      data-testid="regime-coverage"
      className={`px-3 py-2.5 border rounded-sm ${
        limited ? "border-amber-500/40 bg-amber-500/[0.07]" : "border-white/[0.08] bg-white/[0.02]"
      }`}
    >
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`text-[11px] font-semibold uppercase tracking-wide ${limited ? "text-amber-400" : "text-slate-400"}`}>
          {limited ? "⚠ Regime coverage" : "Regime coverage"}
        </span>
        <span className="text-[11px] text-slate-400">{cov.days} forward day{cov.days === 1 ? "" : "s"}</span>
        <div className="flex items-center gap-3 ml-auto">
          {["BULL", "SIDEWAYS", "BEAR"].map((r) => {
            const n = counts[r] || 0;
            const pct = cov.days ? Math.round((100 * n) / cov.days) : 0;
            return (
              <span key={r} className="font-mono text-[11px]">
                <span className={n ? "text-slate-200" : "text-slate-600"}>{r}</span>{" "}
                <span className={n ? "text-white" : "text-slate-600"}>
                  {n}
                  {n ? ` (${pct}%)` : ""}
                </span>
              </span>
            );
          })}
        </div>
      </div>
      {limited && (
        <p className="text-[10px] text-amber-400/80 mt-1.5">
          Conclusion: evidence is regime-limited. Everything below describes how these setups behaved in a{" "}
          {cov.dominant || "single"} regime — not how they behave generally. This warning stays until other regimes
          are actually observed.
        </p>
      )}
    </div>
  );
}

function StateTriad({ evidence, action, production, reason }) {
  return (
    <div data-testid="state-triad" className="grid grid-cols-3 gap-px bg-white/[0.06]">
      <div className="bg-[var(--bg-panel)] px-3 py-2">
        <div className="text-[9px] uppercase tracking-wide text-slate-500">Evidence</div>
        <div className={`font-mono text-[13px] font-semibold ${TIER_TONE[evidence] || "text-slate-300"}`}>
          {evidence || "—"}
        </div>
        <div className="text-[9px] text-slate-600">how strong the evidence is</div>
      </div>
      <div className="bg-[var(--bg-panel)] px-3 py-2">
        <div className="text-[9px] uppercase tracking-wide text-slate-500">Action</div>
        <div className="font-mono text-[13px] font-semibold text-cyan-300">{action || "NO_ROTATION"}</div>
        <div className="text-[9px] text-slate-600">what rotation is permitted to do</div>
      </div>
      <div className="bg-[var(--bg-panel)] px-3 py-2">
        <div className="text-[9px] uppercase tracking-wide text-slate-500">Production</div>
        <div className="font-mono text-[13px] font-semibold text-slate-300">{production || "UNCHANGED"}</div>
        <div className="text-[9px] text-slate-600">what actually changed live</div>
      </div>
      {reason && (
        <div className="col-span-3 bg-[var(--bg-panel)] px-3 py-1.5">
          <span className="text-[10px] text-slate-500">Reason: {reason}</span>
        </div>
      )}
    </div>
  );
}

function ResearchAuditPanel({ research }) {
  if (!research) {
    return (
      <Panel title="Research Audit" testId="research-audit">
        <div className="h-24 animate-pulse bg-white/[0.03] rounded" />
      </Panel>
    );
  }
  const agents = research.agents || [];
  const blocking = research.blocking_reasons || [];
  const tier = research.final_tier || "OBSERVED";
  const claimed = research.claimed_tier;
  const demoted = claimed && claimed !== tier;
  const rot = research.rotation || {};
  const cov = research.regime_coverage || {};
  const primaryReason = cov.regime_limited
    ? "regime coverage insufficient"
    : blocking.length
    ? blocking[0]
    : null;

  return (
    <Panel title="Research Audit · independent verification" testId="research-audit" className="p-0">
      {/* Three concepts kept visually separate: SUGGESTIVE is not "almost
          proven", and MONITOR_ONLY is not something that already took effect. */}
      <StateTriad
        evidence={tier}
        action={rot.permission}
        production={research.production_state}
        reason={primaryReason}
      />

      <div className="px-3 py-2.5 border-b border-white/[0.05]">
        <RegimeCoverageBanner cov={cov} />
      </div>

      <div className="px-3 py-2.5 border-b border-white/[0.05]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <div className="flex items-center gap-1.5">
            {TIER_LADDER.map((t, i) => (
              <span
                key={t}
                className={`text-[9px] font-mono px-1.5 py-0.5 rounded-sm ${
                  TIER_LADDER.indexOf(tier) >= i
                    ? "bg-cyan-500/15 text-cyan-300"
                    : "bg-white/[0.03] text-slate-600"
                }`}
              >
                {t}
              </span>
            ))}
          </div>
          {demoted && <span className="text-[10px] text-slate-500">capped down from {claimed}</span>}
          <span className="text-[10px] text-slate-500 ml-auto">
            {research.reaudit_progress ? `${research.reaudit_progress} to re-audit` : ""}
            {research.new_days != null ? ` · ${research.new_days} new day(s)` : ""}
            {research.wall_ms != null ? ` · ${research.wall_ms}ms` : ""}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-px bg-white/[0.06]">
        {agents.map((a) => (
          <div key={a.name} className="bg-[var(--bg-panel)] px-2.5 py-2" title={a.headline || a.error || ""}>
            <div className="text-[10px] text-slate-500 truncate">{a.title || a.name}</div>
            <div className={`font-mono text-[12px] font-semibold ${VERDICT_TONE[a.verdict] || "text-slate-400"}`}>
              {a.verdict}
            </div>
            {a.headline && (
              <div className="text-[9px] text-slate-600 mt-0.5 line-clamp-2">{a.headline}</div>
            )}
          </div>
        ))}
      </div>

      {/* A tier is never shown without the reasons that constrain it. */}
      <div className="px-3 py-2.5 border-t border-white/[0.05]">
        <div className="text-[10px] uppercase tracking-wide text-slate-500 mb-1.5">
          {research.robust_allowed ? "Promotion allowed — supporting evidence" : `Blocking ROBUST · ${blocking.length}`}
        </div>
        {blocking.length ? (
          <ul className="space-y-1">
            {blocking.map((b, i) => (
              <li key={i} className="text-[11px] text-slate-400 flex gap-1.5">
                <span className="text-bear">•</span>
                <span>{b}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[11px] text-slate-500">No blocking reason recorded.</p>
        )}
        {(research.conflicts || []).length > 0 && (
          <div className="mt-2 pt-2 border-t border-white/[0.05]">
            <div className="text-[10px] uppercase tracking-wide text-slate-500 mb-1">Agent conflicts</div>
            {research.conflicts.map((c, i) => (
              <div key={i} className="text-[11px] text-amber-400/90">
                {(c.between || []).join(" ↔ ")} — {c.detail || c.text || c.code}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="px-3 py-2 border-t border-white/[0.05] flex flex-wrap gap-x-3 gap-y-1">
        {research.min_trl_note && (
          <span className="text-[10px] text-slate-600">{research.min_trl_note}</span>
        )}
        {research.snapshot_intact === true && (
          <span className="text-[10px] text-slate-600">Snapshot verified unmodified after parallel run.</span>
        )}
        {research.run_id && (
          <span className="text-[10px] text-slate-600 font-mono ml-auto">run {research.run_id}</span>
        )}
      </div>
      {research.firewall && (
        <p className="px-3 py-2 text-[10px] text-slate-500 border-t border-white/[0.05]">{research.firewall}</p>
      )}
    </Panel>
  );
}

function StrategyRotationPanel({ research }) {
  const rot = (research && research.rotation) || {};
  const recs = rot.recommendations || [];
  if (!research) return null;

  return (
    <Panel title="Strategy Rotation · recommend-only" testId="strategy-rotation" className="p-0">
      <div className="px-3 py-2 border-b border-white/[0.05] flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="text-[11px] text-slate-400">
          Permission:{" "}
          <span className="font-mono text-slate-200">{rot.permission || "NO_ROTATION"}</span>
        </span>
        <span className="text-[11px] text-slate-400">
          Best tier:{" "}
          <span className={`font-mono ${TIER_TONE[rot.best_tier] || "text-slate-300"}`}>{rot.best_tier || "—"}</span>
        </span>
        {rot.frozen && <span className="text-[11px] text-bear">FROZEN — research integrity failed</span>}
        <span className={`text-[11px] ml-auto ${rot.any_change_recommended ? "text-amber-400" : "text-slate-500"}`}>
          {rot.any_change_recommended ? "Change proposed for human review" : "No change recommended"}
        </span>
      </div>

      {recs.length ? (
        <div className="divide-y divide-white/[0.05]">
          {recs.map((r) => (
            <div key={r.strategy} className="px-3 py-2.5">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-[12px] text-white">{r.strategy}</span>
                <span className={`font-mono text-[11px] ${ROT_TONE[r.recommended_status] || "text-slate-300"}`}>
                  {r.current_status}
                  {r.changed ? ` → ${r.recommended_status}` : ""}
                </span>
                <span className={`text-[10px] font-mono ${TIER_TONE[r.evidence_tier] || "text-slate-500"}`}>
                  {r.evidence_tier}
                </span>
                <span className="text-[10px] text-slate-500">
                  {r.sample_size} trades · {r.regime}
                </span>
                <span
                  className={`font-mono text-[11px] tabular-nums ml-auto ${
                    r.net_pnl >= 0 ? "text-bull" : "text-bear"
                  }`}
                >
                  {fmtINR(r.net_pnl)}
                </span>
              </div>
              <p className="text-[10px] text-slate-500 mt-1">{r.reason}</p>
              {/* "Why NOT rotate" is the useful part -- unmet criteria are
                  shown explicitly rather than left to be inferred. */}
              {(r.criteria || []).length > 0 && (
                <div className="mt-1.5 grid grid-cols-1 md:grid-cols-2 gap-x-4 gap-y-0.5">
                  {r.criteria.map((c) => (
                    <div key={c.code} className="flex items-start gap-1.5">
                      <span className={`text-[10px] font-mono ${c.met ? "text-bull" : "text-bear"}`}>
                        {c.met ? "✓" : "✗"}
                      </span>
                      <span className={`text-[10px] ${c.met ? "text-slate-400" : "text-slate-500"}`}>{c.label}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="mt-1.5 text-[10px] text-slate-500">
                Action: <span className="font-mono text-slate-400">NO LIVE CHANGE</span>
                <span className="text-slate-600"> · production {r.production_effect || "NONE"}</span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="px-3 py-6 text-center text-[11px] text-slate-500">
          {rot.error || "No strategy evidence available yet."}
        </div>
      )}
      <p className="px-3 py-2 text-[10px] text-slate-500 border-t border-white/[0.05]">
        Advisory only — rotation never enables or disables a strategy, changes a threshold, allocates capital, or opens
        or closes a position. A human decides, out of band.
      </p>
    </Panel>
  );
}

function RiskTab({ ov, sl, research }) {
  const r = ov.risk || {};
  const learning = ov.learning || [];
  const exposure = Object.entries(r.sector_exposure || {}).sort(([, a], [, b]) => b - a);
  const warnings = r.warnings || [];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-7 space-y-4">
        <Panel title="Risk Gauges" testId="risk-gauges">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06]">
            <Cell label="Open Risk" value={r.risk_pct != null ? fmtPct(r.risk_pct) : "—"} sub={r.total_risk != null ? fmtINR(r.total_risk, { compact: true }) : ""} tone="amber" />
            <Cell label="Deployed" value={r.deployed_pct != null ? fmtPct(r.deployed_pct) : "—"} sub={r.deployed != null ? fmtINR(r.deployed, { compact: true }) : ""} />
            <Cell label="Cash" value={r.cash_pct != null ? fmtPct(r.cash_pct) : "—"} sub={r.cash != null ? fmtINR(r.cash, { compact: true }) : ""} tone="bull" />
            <Cell label="Positions" value={`${r.n_positions ?? 0} / ${r.max_positions ?? "—"}`} sub={r.slots_available != null ? `${r.slots_available} slots free` : ""} />
          </div>
          <div className="mt-3 flex items-center justify-between px-1">
            <span className="text-[11px] text-slate-500">Portfolio Heat</span>
            <span className={`font-mono text-sm font-semibold ${heatTone(r.portfolio_heat)}`}>{r.portfolio_heat || "—"}</span>
          </div>
        </Panel>

        <Panel title="Sector Exposure" testId="sector-exposure">
          {exposure.length ? (
            <div className="space-y-2">
              {exposure.map(([s, pct]) => (
                <div key={s} className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-slate-400 w-28 truncate">{s}</span>
                  <div className="flex-1 h-4 bg-white/[0.04] rounded-sm overflow-hidden">
                    <div className={`h-full ${pct > 25 ? "bg-bear/50" : "bg-cyan-500/40"}`} style={{ width: `${Math.min(pct * 3, 100)}%` }} />
                  </div>
                  <span className="font-mono text-[11px] text-slate-300 tabular-nums w-12 text-right">{fmtPct(pct)}</span>
                </div>
              ))}
              {r.max_sector_name && (
                <p className="text-[10px] text-slate-500 mt-2">Max: {r.max_sector_name} at {fmtPct(r.max_sector)} (cap 25%).</p>
              )}
            </div>
          ) : (
            <Empty icon="🧭" title="No sector exposure" sub="Open positions are required to compute exposure." />
          )}
        </Panel>
      </div>

      <div className="lg:col-span-5 space-y-4">
        <Panel title="Risk Alerts" testId="risk-alerts">
          {warnings.length ? (
            <ul className="space-y-2">
              {warnings.map((w, i) => (
                <li key={i} className="flex items-start gap-2 text-[12px] text-amber-300">
                  <span>⚠</span><span>{typeof w === "string" ? w : w.message || JSON.stringify(w)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon="🛡️" title="All limits within range" sub="No risk-rule breaches." />
          )}
        </Panel>

        {/* ai_assisted: true — Learning Engine moved into the retired self-learning block below */}
      </div>
      </div>
      <details data-testid="self-learning-retired" className="border border-white/[0.06] p-2">
        <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300 select-none">Self-learning stack (retired)</summary>
        <div className="space-y-4 mt-3">
        <BrainMap sl={sl} />
        <ResearchAuditPanel research={research} />
        <StrategyRotationPanel research={research} />
        <AgentsPanel sl={sl} />
        <Panel title="Learning Engine" testId="learning-engine">
          {learning.length ? (
            <ul className="space-y-2">
              {learning.map((l, i) => (
                <li key={i} className="text-[12px] text-slate-300 leading-relaxed border-b border-white/[0.04] pb-2">
                  {typeof l === "string" ? l : l.insight || l.message || JSON.stringify(l)}
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon="🤖" title="No learning insights yet" sub="Insights appear after more closed trades accumulate." />
          )}
        </Panel>
        </div>
      </details>
    </div>
  );
}

/* ─────────────────────────── Rotation ─────────────────────────── */
function RotationTab({ ov }) {
  const rot = ov.rotation || {};
  const ranked = rot.ranked || [];
  const recs = rot.recommendations || [];
  const wkTone = (w) => (w >= 25 ? "text-bear" : w >= 12 ? "text-amber-400" : "text-bull");
  return (
    <div className="space-y-4">
      <p className="text-[11px] text-slate-500 -mt-1">Advisory only — no trades placed. Shows which positions could be rotated for a stronger setup.</p>

      <Panel title="Portfolio Health Ranking" testId="rotation-ranking" className="p-0">
        {ranked.length ? (
          <div className="divide-y divide-white/[0.05]">
            {ranked.map((r, i) => (
              <div key={r.symbol} className="flex items-center gap-3 px-3 py-2.5 hover:bg-[var(--bg-elevated)] transition-colors">
                <span className="font-mono text-[11px] text-slate-500 w-5">{i + 1}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[13px] text-white font-medium">{r.symbol}</span>
                    <span className="text-[10px] text-slate-500">{r.days_held}d</span>
                    {r.current_score != null && (
                      <span className="text-[10px] text-slate-500">Score {r.entry_score}→{r.current_score}</span>
                    )}
                    {r.t1_hit && <span className="text-[10px] text-bull">✅ T1</span>}
                  </div>
                  {r.remaining_rr != null && (
                    <div className="text-[10px] text-slate-600 mt-0.5">Rem R:R {fmtNum(r.remaining_rr)}</div>
                  )}
                </div>
                <div className="text-right">
                  <div className={`font-mono text-[13px] tabular-nums ${r.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(r.pnl_pct)}</div>
                  <div className={`font-mono text-[10px] ${wkTone(r.weakness_score)}`}>Weakness {r.weakness_score}/40</div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="p-6"><Empty icon="🔄" title="No open positions to analyse" sub="Rotation ranks open positions against fresh opportunities." /></div>
        )}
      </Panel>

      <Panel title={`Recommendations · ${recs.length}`} testId="rotation-recs">
        {recs.length ? (
          <div className="space-y-2">
            {recs.map((rec, i) => {
              const strong = rec.label === "Strong Rotate";
              return (
                <div key={i} className="border border-white/[0.06] rounded-sm p-3 bg-[var(--bg-card)]">
                  <div className="flex items-center justify-between mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className={strong ? "text-bear" : "text-amber-400"}>{strong ? "🔴" : "🟡"}</span>
                      <span className="font-mono text-[12px] text-white">
                        {rec.existing_symbol} <span className="text-slate-500">→</span> {rec.new_symbol}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-slate-400">[{rec.rotation_score}/100] {rec.label}</span>
                  </div>
                  {rec.summary && <p className="text-[11px] text-slate-400 leading-relaxed mb-1.5">{rec.summary}</p>}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-x-4 gap-y-0.5">
                    {(rec.reasons_for || []).map((x, j) => (
                      <div key={`f${j}`} className="text-[10px] text-bull/80 leading-snug">{x}</div>
                    ))}
                    {(rec.reasons_against || []).map((x, j) => (
                      <div key={`a${j}`} className="text-[10px] text-bear/80 leading-snug">{x}</div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="text-[12px] text-bull flex items-center gap-2"><span>✓</span> No rotation needed — hold existing positions.</div>
        )}
      </Panel>
    </div>
  );
}

/* ─────────────────────────── Intraday ─────────────────────────── */
function IntradayTab({ ov, navigate }) {
  const id = ov.intraday || {};
  const positions = id.open_positions || [];
  const closed = id.closed_trades || [];
  const hhmm = (t) => (t ? String(t).slice(11, 16) : "—");
  const totalPnl = id.total_pnl ?? 0;

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmtDay = (iso) => {
    const p = String(iso || "").split("-");
    return p.length === 3 ? `${parseInt(p[2], 10)} ${MONTHS[parseInt(p[1], 10) - 1] || "?"}` : "—";
  };

  // Use authoritative per-day P&L from the backend (full DB, not the 20-trade window)
  const todayKey = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const today = {
    pnl: id.today_pnl ?? 0,
    n:   id.today_trades ?? 0,
  };
  const prevKey = id.prev_day_date || null;
  const prev = prevKey ? { pnl: id.prev_day_pnl ?? 0, n: id.prev_day_trades ?? 0 } : null;

  return (
    <div className="space-y-4">
      <div className="text-[11px] text-slate-400 leading-relaxed">
        Intraday v2/ICS book retired 2026-11; no new entries. History below. The pool started at{" "}
        {fmtINR(id.starting_capital || 100000, { compact: true })}, isolated from the swing portfolio; positions were squared off before close.
      </div>

      {/* Hero stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08]">
        <Stat label="Pool" value={fmtINR(id.starting_capital || 100000, { compact: true })} tone="default" testId="id-stat-pool" />
        <Stat label="Cash" value={fmtINR(id.cash || 0, { compact: true })} tone="default" testId="id-stat-cash" />
        <Stat label="Deployed" value={fmtINR(id.positions_value || 0, { compact: true })} tone="cyan" testId="id-stat-deployed" />
        <Stat label="Realized" value={fmtINR(id.realized_pnl || 0, { compact: true, sign: true })} tone={(id.realized_pnl ?? 0) >= 0 ? "bull" : "bear"} sub="cumulative" testId="id-stat-realized" />
        <Stat label="Today's P&L" value={fmtINR(today.pnl, { compact: true, sign: true })} tone={today.pnl >= 0 ? "bull" : "bear"} sub={`${fmtDay(todayKey)} · ${today.n} trade${today.n === 1 ? "" : "s"}`} testId="id-stat-today" />
        <Stat label="Prev Day P&L" value={prev ? fmtINR(prev.pnl, { compact: true, sign: true }) : "—"} tone={prev ? (prev.pnl >= 0 ? "bull" : "bear") : "default"} sub={prev ? `${fmtDay(prevKey)} · ${prev.n} trade${prev.n === 1 ? "" : "s"}` : "no prior session"} testId="id-stat-prevday" />
        <Stat label="Unrealized" value={fmtINR(id.unrealized_pnl || 0, { compact: true, sign: true })} tone={(id.unrealized_pnl ?? 0) >= 0 ? "bull" : "bear"} testId="id-stat-unrealized" />
        <Stat label="Total P&L" value={fmtPct(id.return_pct || 0)} tone={totalPnl >= 0 ? "bull" : "bear"} sub="return on pool" testId="id-stat-total" />
      </div>

      <Panel title={`Open Intraday Positions · ${positions.length}`} testId="id-positions" className="p-0">
        {positions.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[640px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Symbol</Th><Th>Qty</Th><Th>Entry</Th><Th>LTP</Th><Th>Stop</Th><Th>Target</Th><Th>ICS</Th><Th>Entered</Th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <tr
                    key={p.symbol}
                    onClick={() => navigate(`/stock/${p.symbol}`)}
                    data-testid={`id-position-${p.symbol}`}
                    className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">
                      {p.symbol}
                      {p.src === "alert" && (
                        <span
                          title={p.reason || "Volume-alert sourced (ICS-confirmed)"}
                          className="ml-1.5 px-1 py-[1px] rounded text-[8px] font-semibold uppercase tracking-wide bg-amber-500/15 text-amber-400 align-middle"
                        >
                          Alert
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{p.qty}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(p.entry)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] tabular-nums"><LivePrice symbol={p.symbol} /></td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{p.stop != null ? fmtNum(p.stop) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bull tabular-nums">{p.target != null ? fmtNum(p.target) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] accent-cyan tabular-nums">{p.ics ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{hhmm(p.entry_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="⚡" title="No open intraday positions" sub="Book retired; no new intraday entries are taken." /></div>
        )}
      </Panel>

      <Panel title={`Closed Intraday Trades · ${closed.length}`} testId="id-closed" className="p-0">
        {closed.length ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse min-w-[640px]">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th left>Symbol</Th><Th>Entry</Th><Th>Exit</Th><Th>Qty</Th><Th>P&L</Th><Th>P&L%</Th><Th left>Reason</Th><Th>Time</Th>
                </tr>
              </thead>
              <tbody>
                {closed.map((c, i) => (
                  <tr key={`${c.symbol}-${i}`} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors">
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">
                      {c.symbol}
                      {c.src === "alert" && (
                        <span className="ml-1.5 px-1 py-[1px] rounded text-[8px] font-semibold uppercase tracking-wide bg-amber-500/15 text-amber-400 align-middle">
                          Alert
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(c.entry)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(c.exit)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{c.qty}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${(c.pnl ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(c.pnl, { compact: true, sign: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${(c.pnl_pct ?? 0) >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(c.pnl_pct)}</td>
                    <td className="px-3 py-2 text-left text-[11px] text-slate-400">{c.exit_reason}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{hhmm(c.exit_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6"><Empty icon="📋" title="No closed intraday trades yet" sub="Trades appear after a stop, target, or the EOD square-off." /></div>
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

const Cell = ({ label, value, sub, tone }) => {
  const toneCls = { bull: "text-bull", bear: "text-bear", cyan: "accent-cyan", amber: "text-amber-400" }[tone] || "text-white";
  return (
    <div className="bg-[var(--bg-card)] p-3">
      <div className="text-[9px] tracking-[0.14em] uppercase text-slate-500 mb-1">{label}</div>
      <div className={`font-mono text-[15px] font-semibold tabular-nums ${toneCls}`}>{value}</div>
      {sub ? <div className="font-mono text-[10px] text-slate-500 mt-0.5">{sub}</div> : null}
    </div>
  );
};

const Th = ({ children, left }) => (
  <th className={`px-3 py-2 font-medium ${left ? "text-left" : "text-right"}`}>{children}</th>
);

function PerfTable({ rows, cols, empty }) {
  if (!rows || !rows.length) return <div className="p-6"><Empty icon="📊" title={empty} /></div>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse">
        <thead>
          <tr className="text-[10px] tracking-[0.12em] uppercase text-slate-500 border-b border-white/[0.08]">
            {cols.map((c) => <Th key={c.k} left={c.left}>{c.label}</Th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors">
              {cols.map((c) => {
                const raw = row[c.k];
                const val = c.fmt ? c.fmt(raw) : raw;
                const tone = c.pnl ? (raw >= 0 ? "text-bull" : "text-bear") : "text-slate-300";
                return (
                  <td key={c.k} className={`px-3 py-2 font-mono text-[12px] tabular-nums ${c.left ? "text-left text-slate-200" : `text-right ${tone}`}`}>
                    {val}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TradeLine = ({ label, trade, good }) => {
  if (!trade || !trade.symbol) return <div className="flex items-center justify-between text-[12px]"><span className="text-slate-500">{label}</span><span className="text-slate-600">—</span></div>;
  const pnl = trade.pnl ?? 0;
  return (
    <div className="flex items-center justify-between">
      <div className="flex items-center gap-2">
        <span className={`text-[10px] uppercase tracking-wide ${good ? "text-bull" : "text-bear"}`}>{label}</span>
        <span className="font-mono text-[13px] text-white">{trade.symbol}</span>
      </div>
      <span className={`font-mono text-[13px] tabular-nums ${pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(pnl, { compact: true, sign: true })}</span>
    </div>
  );
};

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
        <Stat label="Value" value={fmtINR(p5.value, { compact: true })} tone="default" sub="invested (at cost)" testId="p5-value" />
        <Stat label="P&L" value={fmtINR(p5.pnl, { compact: true, sign: true })} tone={tone(p5.pnl)} testId="p5-pnl" />
        <Stat label="Momentum" value={m.regime || "—"} tone={m.regime === "RISK_ON" ? "bull" : "amber"} sub={`${(m.holdings || []).length} stocks · cash ${fmtINR(m.cash, { compact: true })}`} testId="p5-mom" />
        <Stat label="Condor sleeve" value={fmtINR(c.sleeve, { compact: true })} tone="cyan" sub={`${(c.open || []).length} open`} testId="p5-condor" />
        <Stat label="Condor trades" value={`${c.wins ?? 0}/${c.trades ?? 0} won`} tone={tone(c.net)} sub={fmtINR(c.net, { compact: true, sign: true })} testId="p5-ctrades" />
      </div>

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
            <table className="w-full"><thead><tr><th className={th}>Symbol</th><th className={th}>Shares</th><th className={th}>Entry</th><th className={th}>Since</th></tr></thead>
              <tbody>{m.holdings.map((h) => (<tr key={h.symbol} className="border-t border-white/[0.04]"><td className={td}>{h.symbol}{h.frozen ? " (frozen)" : ""}</td><td className={td}>{fmtNum(h.shares, 0)}</td><td className={td}>{fmtNum(h.entry_price)}</td><td className={td}>{h.entry_date}</td></tr>))}</tbody></table>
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

      <details data-testid="p5-retired-details">
        <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300 select-none">Retired strategies</summary>
        <Panel title="Retired strategies (entries off — history kept)" testId="p5-retired" className="mt-2">
          <ul className="text-xs text-slate-400 space-y-1">
            {(p5.retired || []).map((r) => (<li key={r.name}><span className="text-slate-200">{r.name}</span> — off since {r.since}: {r.why}</li>))}
          </ul>
        </Panel>
      </details>
    </div>
  );
}
