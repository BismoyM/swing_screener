import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";
import { LivePrice } from "../components/LivePrice";

const PALETTE = ["#00e5cc", "#7c6bff", "#10b981", "#f59e0b", "#3b82f6", "#ef4444", "#94a3b8", "#22d3ee"];

export default function Portfolio() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["portfolio"], queryFn: endpoints.portfolio });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const t = data.totals || {};
  const rm = data.risk_map || {};
  const lt = data.lt_totals || {};
  const ltRows = data.long_term_holdings || [];
  const heatTone = { HOT: "bear", WARM: "warn", COOL: "bull" }[t.portfolio_heat] || "default";
  const dayMtm = t.open_day_mtm != null ? t.open_day_mtm : t.open_mtm;
  const mtmPctCap = t.open_day_mtm_pct != null
    ? t.open_day_mtm_pct
    : (t.total_capital ? (t.open_mtm / t.total_capital) * 100 : 0);

  return (
    <div className="p-4 min-h-full" data-testid="portfolio-page">
      <PageHeader title="Portfolio" subtitle={`${t.positions_open} open · ${t.holdings_count} holdings · heat ${t.portfolio_heat}`} />

      {/* Command Center — full portfolio (long-term holdings + open trades), mirrors platform hero */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-px bg-white/[0.06] border border-white/[0.08] mb-4" data-testid="pf-command-center">
        <Metric label="Today MTM" value={fmtINR(dayMtm, { decimals: 0, sign: true })} sub={`${fmtNum(mtmPctCap, 2)}% of capital`} tone={dayMtm >= 0 ? "bull" : "bear"} testId="pf-mtm" />
        <Metric label="Total Return" value={fmtINR(t.realized_pnl, { decimals: 0, sign: true })} sub={`${fmtNum(t.win_rate_pct, 1)}% win rate · ${t.closed_trades} trades`} tone={t.realized_pnl >= 0 ? "bull" : "bear"} testId="pf-return" />
        {t.avg_r != null && <Metric label="Avg R" value={`${fmtNum(t.avg_r, 2)}R`} sub="realized" tone="default" testId="pf-avgr" />}
        <Metric label="Deployed" value={fmtINR(t.deployed, { decimals: 0 })} sub={`${t.deployed_pct}% of ${fmtINR(t.total_capital, { decimals: 0 })}`} tone="warn" testId="pf-deployed" />
        <Metric label="Cash" value={fmtINR(t.cash, { decimals: 0 })} sub={`${t.cash_pct}% free`} tone="bull" testId="pf-cash" />
        <Metric label="Positions" value={`${t.positions_open} / ${t.max_positions}`} sub={`${t.holdings_count} holdings`} tone="default" testId="pf-positions" />
        <Metric label="Heat" value={t.portfolio_heat} sub={`${t.deployed_pct}% deployed`} tone={heatTone} testId="pf-heat" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Open positions table */}
        <div className="lg:col-span-8">
          <Panel
            title="Open Positions"
            testId="holdings-table"
            className="p-0"
            action={<span className="font-mono text-[11px] text-slate-400">{t.positions_open} / {t.max_positions} · swing journal</span>}
          >
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <th className="px-3 py-2 text-left font-medium">Symbol</th>
                  <th className="px-3 py-2 text-left font-medium">Sector</th>
                  <th className="px-3 py-2 text-right font-medium">Qty</th>
                  <th className="px-3 py-2 text-right font-medium">Entry</th>
                  <th className="px-3 py-2 text-right font-medium">LTP</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                  <th className="px-3 py-2 text-right font-medium">P&L</th>
                  <th className="px-3 py-2 text-right font-medium">P&L%</th>
                  <th className="px-3 py-2 text-right font-medium">Days</th>
                </tr>
              </thead>
              <tbody>
                {data.holdings?.map((h) => (
                  <tr
                    key={h.symbol}
                    onClick={() => navigate(`/stock/${h.symbol}`)}
                    data-testid={`holding-${h.symbol}`}
                    className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{h.symbol}</td>
                    <td className="px-3 py-2 text-left text-[12px] text-slate-400">{h.sector}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(h.qty, 0)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(h.entry)}</td>
                    <td className="px-3 py-2 text-right text-slate-200 text-[13px]"><LivePrice symbol={h.symbol} /></td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-200 tabular-nums">{fmtINR(h.current_value, { compact: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${h.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(h.pnl, { compact: true, sign: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${h.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(h.pnl_pct)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-500 tabular-nums">{h.days_held}d</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>

        {/* Allocation + risk */}
        <div className="lg:col-span-4 space-y-4">
          <Panel title="Sector Allocation" testId="allocation">
            <ResponsiveContainer width="100%" height={200}>
              <PieChart>
                <Pie
                  data={data.sector_exposure}
                  dataKey="value"
                  nameKey="sector"
                  innerRadius={54}
                  outerRadius={82}
                  paddingAngle={2}
                  stroke="none"
                  isAnimationActive={false}
                >
                  {data.sector_exposure?.map((_, i) => (
                    <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ background: "#12161d", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 12 }}
                  formatter={(v, n, p) => [`${fmtINR(v, { compact: true })} · ${p.payload.pct}%`, p.payload.sector]}
                />
              </PieChart>
            </ResponsiveContainer>
            <div className="space-y-1.5 mt-2">
              {data.sector_exposure?.map((s, i) => (
                <div key={s.sector} className="flex items-center gap-2 text-[12px]">
                  <span className="w-2 h-2 rounded-sm shrink-0" style={{ background: PALETTE[i % PALETTE.length] }} />
                  <span className="text-slate-400 flex-1">{s.sector}</span>
                  <span className="font-mono text-slate-300 tabular-nums">{s.pct}%</span>
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="Risk Map" testId="risk-map">
            <div className="grid grid-cols-3 gap-px bg-white/[0.06]">
              <RiskCell label="Low" value={rm.low} tone="bull" />
              <RiskCell label="Medium" value={rm.medium} tone="warn" />
              <RiskCell label="High" value={rm.high} tone="bear" />
            </div>
          </Panel>
        </div>
      </div>

      {/* Long-term Holdings — broker HOLDINGS_META, snapshot-priced (matches platform) */}
      {ltRows.length > 0 && (
        <div className="mt-4">
          <Panel
            title="Long-term Holdings"
            testId="lt-holdings-table"
            className="p-0"
            action={
              <span className="font-mono text-[11px] flex items-center gap-3">
                <span className="text-slate-400">{lt.count} holdings</span>
                <span className="text-slate-500">inv {fmtINR(lt.invested, { compact: true })}</span>
                <span className={lt.pnl >= 0 ? "text-bull" : "text-bear"}>
                  {fmtINR(lt.pnl, { compact: true, sign: true })} ({fmtPct(lt.pnl_pct)})
                </span>
              </span>
            }
          >
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <th className="px-3 py-2 text-left font-medium">Symbol</th>
                  <th className="px-3 py-2 text-left font-medium">Sector</th>
                  <th className="px-3 py-2 text-right font-medium">Qty</th>
                  <th className="px-3 py-2 text-right font-medium">Entry</th>
                  <th className="px-3 py-2 text-right font-medium">LTP</th>
                  <th className="px-3 py-2 text-right font-medium">Invested</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                  <th className="px-3 py-2 text-right font-medium">P&L</th>
                  <th className="px-3 py-2 text-right font-medium">P&L%</th>
                </tr>
              </thead>
              <tbody>
                {ltRows.map((h) => (
                  <tr
                    key={h.symbol}
                    onClick={() => navigate(`/stock/${h.symbol}`)}
                    data-testid={`lt-holding-${h.symbol}`}
                    className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{h.symbol}</td>
                    <td className="px-3 py-2 text-left text-[12px] text-slate-400">{h.sector}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(h.shares, 0)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(h.entry)}</td>
                    <td className="px-3 py-2 text-right text-slate-200 text-[13px]"><LivePrice symbol={h.symbol} /></td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtINR(h.invested, { compact: true })}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-200 tabular-nums">{h.current_value != null ? fmtINR(h.current_value, { compact: true }) : "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${h.pnl == null ? "text-slate-500" : h.pnl >= 0 ? "text-bull" : "text-bear"}`}>{h.pnl != null ? fmtINR(h.pnl, { compact: true, sign: true }) : "—"}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${h.pnl_pct == null ? "text-slate-500" : h.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{h.pnl_pct != null ? fmtPct(h.pnl_pct) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      )}
    </div>
  );
}

const Metric = ({ label, value, sub, tone, testId }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", warn: "text-warn" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4" data-testid={testId}>
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value}</div>
      {sub != null && <div className="text-[11px] text-slate-500 mt-1 tabular-nums">{sub}</div>}
    </div>
  );
};

const RiskCell = ({ label, value, tone }) => {
  const toneCls = { bull: "text-bull", warn: "text-warn", bear: "text-bear" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-3 text-center">
      <div className={`font-mono text-2xl font-semibold ${toneCls}`}>{value ?? 0}</div>
      <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mt-1">{label}</div>
    </div>
  );
};
