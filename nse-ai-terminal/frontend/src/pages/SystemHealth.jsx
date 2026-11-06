import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { Activity, CheckCircle2, Clock } from "lucide-react";

const statusMeta = {
  green: { dot: "green", label: "OK", tone: "text-bull" },
  amber: { dot: "amber", label: "Warn", tone: "text-warn" },
  red: { dot: "red", label: "Fail", tone: "text-bear" },
};
const SEV = { red: 0, amber: 1, green: 2 };
const overallMeta = {
  PASS: { cls: "decision-go", dot: "green" },
  WARN: { cls: "decision-cautious", dot: "amber" },
  FAIL: { cls: "decision-nogo", dot: "red" },
};

export default function SystemHealth() {
  const { data, isLoading } = useQuery({ queryKey: ["systemHealth"], queryFn: endpoints.systemHealth, refetchInterval: 30000 });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const om = overallMeta[data.overall] || overallMeta.WARN;
  const genIst = data.generated_at
    ? new Date(data.generated_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour12: false })
    : null;

  return (
    <div className="p-4 min-h-full" data-testid="system-page">
      <PageHeader
        title="System Health"
        subtitle={data.summary || `${data.checks_pass}/${data.checks_total} checks passing`}
        action={
          <div className={`flex items-center gap-2 px-3 h-8 border rounded-sm text-[12px] font-medium uppercase tracking-wider ${om.cls}`} data-testid="overall-status">
            <span className={`freshness-dot ${om.dot}`} />
            {data.overall}
          </div>
        }
      />

      {/* Summary metrics — real check tallies + snapshot age */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Fresh icon={CheckCircle2} label="Checks Passing" value={`${data.checks_pass} / ${data.checks_total}`} state={data.checks_fail > 0 ? "red" : data.checks_warn > 0 ? "amber" : "green"} testId="sys-checks" />
        <Fresh icon={Activity} label="Market (session)" value={data.market_status || "—"} state={data.market_status === "OPEN" || data.market_status === "LIVE" ? "green" : "amber"} testId="sys-market" />
        <Fresh icon={Clock} label="Data Snapshot" value={data.data_age_str ? `${data.data_age_str} old` : "—"} state="amber" testId="sys-snapshot" />
      </div>

      {/* Checks */}
      <Panel title="Health Checks" testId="services" className="p-0">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <th className="px-4 py-2 text-left font-medium">Check</th>
              <th className="px-4 py-2 text-left font-medium">Status</th>
              <th className="px-4 py-2 text-left font-medium">Detail</th>
            </tr>
          </thead>
          <tbody>
            {/* ai_assisted: true — FAIL first, then WARN, then PASS */}
            {[...(data.services || [])].sort((a, b) => (SEV[a.status] ?? 1) - (SEV[b.status] ?? 1)).map((s) => {
              const meta = statusMeta[s.status] || statusMeta.amber;
              return (
                <tr key={s.key || s.name} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] transition-colors" data-testid={`service-${s.key || s.name}`}>
                  <td className="px-4 py-2.5 text-left text-[13px] text-slate-200 font-medium">{s.name}</td>
                  <td className="px-4 py-2.5 text-left">
                    <span className="flex items-center gap-2">
                      <span className={`freshness-dot ${meta.dot}`} />
                      <span className={`font-mono text-[11px] uppercase tracking-wider ${meta.tone}`}>{s.status_label || meta.label}</span>
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-left text-[12px] text-slate-500">{s.detail}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>

      {genIst && (
        <div className="text-[11px] text-slate-600 mt-3 font-mono" data-testid="sys-generated">
          Health report generated {genIst} IST{data.source === "demo" ? " · fallback" : ""}
        </div>
      )}
    </div>
  );
}

const Fresh = ({ icon: Icon, label, value, state, testId }) => (
  <div className="bg-[var(--bg-card)] p-4 flex items-center gap-3" data-testid={testId}>
    <div className="w-9 h-9 rounded-sm border border-white/[0.08] flex items-center justify-center">
      <Icon size={16} className="accent-cyan" strokeWidth={1.5} />
    </div>
    <div className="flex-1">
      <div className="text-[10px] tracking-[0.16em] uppercase text-slate-500">{label}</div>
      <div className="font-mono text-lg font-semibold text-white tabular-nums">{value}</div>
    </div>
    <span className={`freshness-dot ${state}`} />
  </div>
);
