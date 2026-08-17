import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { AlertTriangle } from "lucide-react";

const statusTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("CONFIRM") || u.includes("READY") || u.includes("VALIDATED")) return "text-bull";
  if (u.includes("EMERG") || u.includes("WATCH") || u.includes("EARLY")) return "text-warn";
  if (u.includes("REJECT") || u.includes("FAIL")) return "text-bear";
  return "accent-violet";
};

const convictionTone = (v) => (v >= 75 ? "text-bull" : v >= 50 ? "text-warn" : "text-slate-400");

export default function Radar() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["radar"], queryFn: endpoints.radar });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  return (
    <div className="p-4 min-h-full" data-testid="radar-page">
      <PageHeader title="Multibagger Radar" subtitle={`Long-horizon discovery · ${data.candidates?.length || 0} candidates · ${data.as_of || ""}`} />

      <div className="flex items-start gap-2 text-[11px] text-warn bg-[rgba(245,158,11,0.06)] border border-[rgba(245,158,11,0.2)] rounded-sm px-3 py-2 mb-4">
        <AlertTriangle size={13} className="mt-0.5 shrink-0" />
        <span>Research candidates only — high-risk, long-horizon discovery. This is <strong>not</strong> a buy recommendation. Do your own diligence.</span>
      </div>

      <Panel title="Discovery Candidates" className="p-0" testId="radar-table">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <th className="px-3 py-2 text-left font-medium w-8">#</th>
              <th className="px-3 py-2 text-left font-medium">Symbol</th>
              <th className="px-3 py-2 text-left font-medium">Sector</th>
              <th className="px-3 py-2 text-right font-medium">Conviction</th>
              <th className="px-3 py-2 text-left font-medium">Discovery Status</th>
              <th className="px-3 py-2 text-right font-medium">TS Score</th>
              <th className="px-3 py-2 text-right font-medium">Mkt Cap</th>
              <th className="px-3 py-2 text-right font-medium">Ref Price</th>
            </tr>
          </thead>
          <tbody>
            {data.candidates?.map((c) => (
              <tr key={c.symbol} onClick={() => navigate(`/stock/${c.symbol}`)} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer">
                <td className="px-3 py-2 text-left font-mono text-[12px] text-slate-500">{c.rank}</td>
                <td className="px-3 py-2 text-left font-mono text-[13px] text-white font-medium">{c.symbol}</td>
                <td className="px-3 py-2 text-left text-[12px] text-slate-400">{c.sector}</td>
                <td className={`px-3 py-2 text-right font-mono text-[13px] font-semibold tabular-nums ${convictionTone(c.conviction_score)}`}>{fmtNum(c.conviction_score, 1)}</td>
                <td className={`px-3 py-2 text-left text-[11px] font-medium ${statusTone(c.discovery_status)}`}>{c.discovery_status}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(c.ts_score, 0)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">{fmtINR(c.market_cap_cr * 1e7, { compact: true, decimals: 0 })}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-200 tabular-nums">{fmtNum(c.entry_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
