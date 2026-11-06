import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";

export default function Tax() {
  const { data, isLoading } = useQuery({ queryKey: ["tax"], queryFn: endpoints.tax });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.stcg || {};
  const ladder = data.advance_tax_ladder || [];

  return (
    <div className="p-4 min-h-full" data-testid="tax-page">
      <PageHeader
        title="Tax"
        subtitle={`FY ${s.fy_start?.slice(0, 4)}-${(Number(s.fy_start?.slice(0, 4)) + 1)?.toString().slice(-2)} · equity STCG only, estimate not filing figure`}
      />

      <div className="grid grid-cols-2 md:grid-cols-5 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Cell label="Gross Profit" value={fmtINR(s.gross_profit, { compact: true, sign: true })} tone="bull" />
        <Cell label="Gross Loss" value={fmtINR(s.gross_loss, { compact: true, sign: true })} tone="bear" />
        <Cell label="Net STCG" value={fmtINR(s.net_stcg, { compact: true, sign: true })} tone={s.net_stcg >= 0 ? "bull" : "bear"} />
        <Cell label={`Est. Tax @ ${fmtNum(s.tax_rate_pct)}%`} value={fmtINR(s.estimated_tax, { compact: true })} tone="warn" />
        <Cell label="Net After Tax" value={fmtINR(s.net_after_tax, { compact: true, sign: true })} tone="default" hint={`${s.fy_trades ?? 0} FY trades`} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-4">
        <div className="lg:col-span-7">
          <Panel title="Advance Tax Ladder" testId="tax-ladder">
            {ladder.length === 0 ? (
              <div className="text-[12px] text-slate-500 p-2">No FY trades yet — nothing due.</div>
            ) : (
              <table className="w-full border-collapse">
                <thead>
                  <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                    <Th>Due Date</Th><Th r>Cumulative %</Th><Th r>Cumulative Due</Th><Th l>Status</Th>
                  </tr>
                </thead>
                <tbody>
                  {ladder.map((row) => (
                    <tr key={row.label} className="border-b border-white/[0.04]">
                      <td className="px-3 py-2 font-mono text-[13px] text-white">{row.due_date}<div className="text-[10px] text-slate-500">{row.label}</div></td>
                      <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{row.cumulative_pct}%</td>
                      <td className="px-3 py-2 text-right font-mono text-[13px] text-white tabular-nums">{fmtINR(row.cumulative_due, { compact: true })}</td>
                      <td className="px-3 py-2">
                        <span className={`text-[10px] tracking-[0.1em] font-medium px-1.5 py-0.5 rounded-sm ${
                          row.status === "NEXT" ? "text-warn bg-[rgba(245,158,11,0.12)]" :
                          row.status === "PAST" ? "text-slate-500 bg-white/[0.04]" :
                          "text-slate-400 bg-white/[0.04]"
                        }`}>{row.status}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          {/* ai_assisted: true — disclaimer folded into footnote */}
          <p className="mt-2 text-[11px] text-slate-500 leading-relaxed" data-testid="tax-disclaimer">{data.disclaimer}</p>
        </div>
        <div className="lg:col-span-5 space-y-4">
          <Panel title="F&O / Options Income" testId="tax-fno-note">
            <p className="text-[12px] text-slate-400 leading-relaxed">{data.fno_note}</p>
          </Panel>
        </div>
      </div>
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
