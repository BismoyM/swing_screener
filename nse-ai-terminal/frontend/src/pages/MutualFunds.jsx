import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";

const PALETTE = ["#00e5cc", "#7c6bff", "#10b981", "#f59e0b", "#3b82f6", "#ef4444", "#94a3b8", "#22d3ee"];

export default function MutualFunds() {
  const { data, isLoading } = useQuery({ queryKey: ["mf"], queryFn: endpoints.mf });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.summary || {};

  return (
    <div className="p-4 min-h-full" data-testid="mf-page">
      <PageHeader title="Mutual Funds" subtitle={`${s.funds} funds · SIP ${fmtINR(s.monthly_sip, { compact: true })}/mo · NAV ${s.nav_date || ""}`} />

      <div className="grid grid-cols-2 md:grid-cols-5 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label="Invested" value={fmtINR(s.invested, { compact: true })} tone="default" />
        <Metric label="Current Value" value={fmtINR(s.current, { compact: true })} tone="default" />
        <Metric label="Total P&L" value={fmtINR(s.pnl, { compact: true, sign: true })} tone={s.pnl >= 0 ? "bull" : "bear"} />
        <Metric label="Return" value={fmtPct(s.pnl_pct)} tone={s.pnl_pct >= 0 ? "bull" : "bear"} />
        <Metric label="Monthly SIP" value={fmtINR(s.monthly_sip, { compact: true })} tone="default" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8">
          <Panel title="Holdings" className="p-0" testId="mf-holdings">
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <th className="px-3 py-2 text-left font-medium">Fund</th>
                  <th className="px-3 py-2 text-right font-medium">Units</th>
                  <th className="px-3 py-2 text-right font-medium">Avg NAV</th>
                  <th className="px-3 py-2 text-right font-medium">NAV</th>
                  <th className="px-3 py-2 text-right font-medium">Invested</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                  <th className="px-3 py-2 text-right font-medium">P&L</th>
                  <th className="px-3 py-2 text-right font-medium">Return</th>
                </tr>
              </thead>
              <tbody>
                {data.funds?.map((f) => (
                  <tr key={f.name} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)]">
                    <td className="px-3 py-2 text-left">
                      <div className="text-[12px] text-white font-medium leading-tight">{f.name}</div>
                      <div className="text-[10px] text-slate-500">{f.category}</div>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(f.units, 2)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtNum(f.avg_nav)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-200 tabular-nums">{fmtNum(f.nav)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtINR(f.invested, { compact: true })}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-200 tabular-nums">{fmtINR(f.current_value, { compact: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${f.pnl >= 0 ? "text-bull" : "text-bear"}`}>{fmtINR(f.pnl, { compact: true, sign: true })}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${f.pnl_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(f.pnl_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>

        <div className="lg:col-span-4">
          <Panel title="Allocation" testId="mf-allocation">
            <div className="space-y-2.5">
              {data.allocation?.map((a, i) => (
                <div key={a.name}>
                  <div className="flex items-center justify-between text-[12px] mb-1">
                    <span className="flex items-center gap-2 text-slate-300 truncate">
                      <span className="w-2 h-2 rounded-sm shrink-0" style={{ background: PALETTE[i % PALETTE.length] }} />
                      <span className="truncate max-w-[150px]">{a.name}</span>
                    </span>
                    <span className="font-mono text-slate-400 tabular-nums shrink-0">{fmtNum(a.pct, 1)}%</span>
                  </div>
                  <div className="h-1.5 bg-white/[0.05] rounded-full overflow-hidden">
                    <div className="h-full rounded-full" style={{ width: `${a.pct}%`, background: PALETTE[i % PALETTE.length] }} />
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}

const Metric = ({ label, value, tone }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", warn: "text-warn" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4">
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value}</div>
    </div>
  );
};
