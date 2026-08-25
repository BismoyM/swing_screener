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

const SUBTABS = ["Overview", "Positions", "Intraday", "Signals", "Analytics", "Risk & Learning", "Rotation"];

const heatTone = (h) =>
  ({ HOT: "text-bear", WARM: "text-amber-400", COOL: "text-bull" }[h] || "text-slate-300");

export default function PaperTrading() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const initialTab = (() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return SUBTABS.includes(t) ? t : "Overview";
  })();
  const [tab, setTab] = useState(initialTab);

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
      await Promise.all([refetchOv(), refetchSignals(), refetchKs()]);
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
        subtitle="Simulated execution · risk-free validation of the edge"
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

      {/* Hero stats — always visible */}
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

      {/* Sub-tab bar */}
      <div className="flex items-center gap-1 mb-4 border-b border-white/[0.08] overflow-x-auto" data-testid="paper-subtabs">
        {SUBTABS.map((t) => (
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

      {tab === "Overview" && <OverviewTab ov={ov} />}
      {tab === "Positions" && <PositionsTab ov={ov} positions={positions} navigate={navigate} />}
      {tab === "Intraday" && <IntradayTab ov={ov} navigate={navigate} />}
      {tab === "Signals" && <SignalsTab ov={ov} signals={signals} />}
      {tab === "Analytics" && <AnalyticsTab ov={ov} />}
      {tab === "Risk & Learning" && <RiskTab ov={ov} />}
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
          <div className="p-6"><Empty icon="📋" title="No open paper positions" sub="Signals that pass the rules will open positions here." /></div>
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
function RiskTab({ ov }) {
  const r = ov.risk || {};
  const learning = ov.learning || [];
  const exposure = Object.entries(r.sector_exposure || {}).sort(([, a], [, b]) => b - a);
  const warnings = r.warnings || [];
  return (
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

  // Daily / previous-session realized P&L, grouped from the same dated closed
  // trades shown in the table below (read-only mirror — no fabricated numbers).
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmtDay = (iso) => {
    const p = String(iso || "").split("-");
    return p.length === 3 ? `${parseInt(p[2], 10)} ${MONTHS[parseInt(p[1], 10) - 1] || "?"}` : "—";
  };
  const byDate = {};
  for (const c of closed) {
    const d = String(c.exit_time || "").slice(0, 10);
    if (!d) continue;
    if (!byDate[d]) byDate[d] = { pnl: 0, n: 0 };
    byDate[d].pnl += Number(c.pnl || 0);
    byDate[d].n += 1;
  }
  const todayKey = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const today = byDate[todayKey] || { pnl: 0, n: 0 };
  const prevKey = Object.keys(byDate).filter((d) => d < todayKey).sort().pop() || null;
  const prev = prevKey ? byDate[prevKey] : null;

  return (
    <div className="space-y-4">
      <div className="text-[11px] text-slate-400 leading-relaxed">
        Separate intraday paper pool — starts at {fmtINR(id.starting_capital || 100000, { compact: true })},
        isolated from the swing portfolio. Entries fire on the engine's <span className="text-slate-200">BUY&nbsp;NOW</span> (ICS ≥ 70);
        all positions are squared off before close (no overnight risk).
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
          <div className="p-6"><Empty icon="⚡" title="No open intraday positions" sub="A BUY NOW (ICS ≥ 70) signal during market hours opens a position here." /></div>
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
