import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR } from "../lib/format";
import { Panel, StatCard } from "../components/Panel";
import { PageHeader } from "./Market";
import { LivePrice } from "../components/LivePrice";

export default function Journal() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["journal"], queryFn: endpoints.journal });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.summary || {};
  const monthMax = Math.max(1, ...(data.monthly_pnl || []).map((m) => Math.abs(m.pnl)));

  return (
    <div className="p-4 min-h-full" data-testid="journal-page">
      <PageHeader
        title="Journal"
        subtitle={`${s.closed_trades} closed · ${s.open_trades} open · realized ${fmtINR(s.realized_pnl, { compact: true, sign: true })}`}
      />

      <div className="grid grid-cols-2 md:grid-cols-6 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Cell label="Realized P&L" value={fmtINR(s.realized_pnl, { compact: true, sign: true })} tone={s.realized_pnl >= 0 ? "bull" : "bear"} />
        <Cell label="Win Rate" value={`${s.win_rate_pct}%`} tone="bull" />
        <Cell label="Profit Factor" value={fmtNum(s.profit_factor)} tone="default" />
        <Cell label="Expectancy" value={`${fmtNum(s.expectancy_r)}R`} tone="default" />
        <Cell label="Best Streak" value={`${s.max_win_streak}W`} hint={`current ${s.current_streak}`} tone="bull" />
        <Cell label="Max Drawdown" value={fmtPct(s.max_drawdown_pct)} tone="bear" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-4">
        <div className="lg:col-span-8">
          <Panel title={`Open Positions · ${data.open?.length}`} className="p-0" testId="journal-open">
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <Th>Symbol</Th><Th l>Setup</Th><Th r>Entry</Th><Th r>LTP</Th><Th r>Stop</Th><Th r>Target</Th><Th r>Qty</Th><Th r>Days</Th><Th r>Risk</Th>
                </tr>
              </thead>
              <tbody>
                {data.open?.map((t) => (
                  <tr key={t.symbol} onClick={() => navigate(`/stock/${t.symbol}`)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                    <td className="px-3 py-2 font-mono text-[13px] text-white font-medium">{t.symbol}<div className="text-[10px] text-slate-500">{t.sector}</div></td>
                    <td className="px-3 py-2 text-[11px]"><span className="setup-chip">{t.setup}</span></td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{fmtNum(t.entry)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] tabular-nums"><LivePrice symbol={t.symbol} /></td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bear tabular-nums">{fmtNum(t.stop)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-bull tabular-nums">{t.target ? fmtNum(t.target) : "—"}</td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-300 tabular-nums">{t.qty}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{t.days_held}d</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtINR(t.risk, { compact: true })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
        <div className="lg:col-span-4 space-y-4">
          <Panel title="Monthly P&L" testId="journal-monthly">
            <div className="space-y-2">
              {data.monthly_pnl?.map((m) => (
                <div key={m.month} className="flex items-center gap-2 text-[12px]">
                  <span className="w-14 text-slate-500 font-mono">{m.month}</span>
                  <div className="flex-1 h-2.5 bg-white/[0.05] rounded-sm overflow-hidden">
                    <div className={`h-full ${m.pnl >= 0 ? "bg-[var(--sem-green)]" : "bg-[var(--sem-red)]"}`} style={{ width: `${(Math.abs(m.pnl) / monthMax) * 100}%` }} />
                  </div>
                  <span className={`w-16 text-right font-mono tabular-nums ${m.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(m.pnl, { compact: true, sign: true })}</span>
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Setup Edge" testId="journal-setups">
            <div className="space-y-2.5">
              {data.setup_breakdown?.map((b) => (
                <div key={b.setup} className="flex items-center justify-between text-[12px]">
                  <span className="setup-chip">{b.setup}</span>
                  <div className="flex items-center gap-3 font-mono">
                    <span className="text-slate-400">{b.trades}T</span>
                    <span className="text-bull">{b.win_rate}%</span>
                    <span className="text-slate-300">{fmtNum(b.expectancy_r)}R</span>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      <Panel title={`Closed Trades · ${data.closed?.length}`} className="p-0" testId="journal-closed">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <Th>Symbol</Th><Th l>Setup</Th><Th r>Entry</Th><Th r>Exit</Th><Th r>Qty</Th><Th r>P&L</Th><Th r>P&L%</Th><Th r>R</Th><Th r>Held</Th><Th l>Exit</Th><Th r>Result</Th>
            </tr>
          </thead>
          <tbody>
            {data.closed?.map((t, i) => (
              <tr key={t.symbol + i} onClick={() => navigate(`/stock/${t.symbol}`)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                <td className="px-3 py-2 font-mono text-[13px] text-white font-medium">{t.symbol}</td>
                <td className="px-3 py-2 text-[11px]"><span className="setup-chip">{t.setup}</span></td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(t.entry)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(t.exit)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{t.qty}</td>
                <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${t.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(t.pnl, { compact: true, sign: true })}</td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${t.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(t.pnl_pct)}</td>
                <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${t.r_multiple >= 0 ? "text-bull" : "text-bear"}`}>{fmtNum(t.r_multiple)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-500 tabular-nums">{t.held_days}d</td>
                <td className="px-3 py-2 text-[11px] text-slate-500">{t.exit_reason}</td>
                <td className="px-3 py-2 text-right">
                  <span className={`text-[10px] tracking-[0.1em] font-medium px-1.5 py-0.5 rounded-sm ${t.result === "WIN" ? "text-bull bg-[rgba(16,185,129,0.1)]" : "text-bear bg-[rgba(239,68,68,0.1)]"}`}>{t.result}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}

const Cell = ({ label, value, hint, tone }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", warn: "text-warn" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4">
      <div className="text-[10px] tracking-[0.16em] uppercase text-slate-500 mb-1.5">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value}</div>
      {hint && <div className="text-[10px] text-slate-500 mt-1">{hint}</div>}
    </div>
  );
};
const Th = ({ children, r, l }) => <th className={`px-3 py-2 font-medium ${r ? "text-right" : "text-left"}`}>{children}</th>;
