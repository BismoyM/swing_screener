import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { ChevronDown, ChevronRight, Sparkles, CheckCircle2, AlertCircle } from "lucide-react";

const confTone = (c = "") => {
  const u = (c || "").toUpperCase();
  if (u.includes("HIGH")) return "text-bull";
  if (u.includes("LOW")) return "text-bear";
  return "text-warn";
};
const tsTone = (v) => (v >= 70 ? "text-bull" : v >= 50 ? "text-warn" : "text-bear");

export default function ResearchAgent() {
  const [open, setOpen] = useState(null);
  const { data, isLoading } = useQuery({ queryKey: ["research-agent"], queryFn: endpoints.researchAgentProfiles });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.summary || {};

  return (
    <div className="p-4 min-h-full" data-testid="research-agent-page">
      <PageHeader title="Research Agent" subtitle="Autonomous thesis-scoring on discovery candidates" />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label="Profiles" value={s.total} tone="default" />
        <Metric label="Thesis Ready" value={s.ready} tone="bull" />
        <Metric label="Avg TS Score" value={fmtNum(s.avg_ts_score, 1)} tone="cyan" />
        <Metric label="AI-Assisted" value={s.ai_used} tone="violet" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {data.profiles?.map((p) => (
          <div key={p.symbol} className="terminal-panel" data-testid={`ra-profile-${p.symbol}`}>
            <div onClick={() => setOpen(open === p.symbol ? null : p.symbol)} className="flex items-center gap-3 px-4 py-3 cursor-pointer hover:bg-[var(--bg-elevated)]">
              <div className="text-slate-500">{open === p.symbol ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[14px] text-white font-semibold">{p.symbol}</span>
                  {p.ai_used && <Sparkles size={12} className="accent-violet" />}
                  {p.ready ? <CheckCircle2 size={13} className="text-bull" /> : <AlertCircle size={13} className="text-warn" />}
                </div>
                <div className="text-[10px] text-slate-500 truncate">{p.company}</div>
              </div>
              <div className="text-right shrink-0">
                <div className={`font-mono text-[16px] font-semibold ${tsTone(p.ts_score)}`}>{p.ts_score}</div>
                <div className="text-[9px] tracking-[0.12em] uppercase text-slate-500">TS · {p.unknown_count} unk</div>
              </div>
            </div>
            <div className="px-4 pb-2">
              <div className="h-1.5 bg-white/[0.05] rounded-full overflow-hidden">
                <div className={`h-full ${p.ts_score >= 70 ? "bg-[var(--sem-green)]" : p.ts_score >= 50 ? "bg-[var(--sem-amber)]" : "bg-[var(--sem-red)]"}`} style={{ width: `${Math.min(100, p.ts_score)}%` }} />
              </div>
            </div>
            {open === p.symbol && (
              <div className="border-t border-white/[0.06] divide-y divide-white/[0.04]">
                {p.answers?.map((a, i) => (
                  <div key={i} className="px-4 py-3">
                    <div className="flex items-start justify-between gap-3 mb-1">
                      <div className="text-[12px] text-slate-300 font-medium">{a.question}</div>
                      <span className={`text-[9px] tracking-[0.1em] uppercase font-medium shrink-0 ${confTone(a.confidence)}`}>{a.confidence}</span>
                    </div>
                    <div className="text-[12px] text-white leading-relaxed">{a.answer}</div>
                    {a.evidence && <div className="text-[11px] text-slate-500 leading-relaxed mt-1">{a.evidence}</div>}
                    {a.source && <div className="text-[10px] text-slate-600 mt-1 font-mono">↳ {a.source}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
      <p className="text-[11px] text-slate-500 mt-4">Thesis scores are machine-generated research aids, not investment advice. Verify every claim against primary filings.</p>
    </div>
  );
}

const Metric = ({ label, value, tone }) => {
  const toneCls = { default: "text-white", bull: "text-bull", cyan: "accent-cyan", violet: "accent-violet" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4">
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value ?? "—"}</div>
    </div>
  );
};
