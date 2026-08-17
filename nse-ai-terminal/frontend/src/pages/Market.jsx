import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR, changeColor } from "../lib/format";
import { Panel } from "../components/Panel";
import {
  BarChart,
  Bar,
  Cell,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { Check, AlertTriangle, TrendingUp, TrendingDown } from "lucide-react";

export default function Market() {
  const { data, isLoading } = useQuery({ queryKey: ["market"], queryFn: endpoints.market, refetchInterval: 15000 });
  if (isLoading || !data) return <div className="p-4"><div className="h-64 terminal-panel animate-pulse" /></div>;

  const idx = data.indices || {};
  const br = data.breadth || {};

  return (
    <div className="p-4 grid-lines min-h-full" data-testid="market-page">
      <PageHeader title="Market & Regime" subtitle="Real-time index, breadth and sector rotation" />

      {/* Indices */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <IndexCard label="NIFTY 50" q={idx.nifty50} testId="index-nifty" />
        <IndexCard label="BANK NIFTY" q={idx.banknifty} testId="index-banknifty" />
        <IndexCard label="INDIA VIX" q={idx.vix} inverse testId="index-vix" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Regime + Why deploy */}
        <div className="lg:col-span-5 space-y-4">
          <Panel title={`Regime · ${data.regime?.state} (${data.regime?.score}/100)`} testId="regime-panel">
            <div className="h-2 bg-white/[0.06] rounded-full overflow-hidden mb-4">
              <div className="h-full bg-[var(--sem-green)]" style={{ width: `${data.regime?.score}%` }} />
            </div>
            <ul className="space-y-2">
              {data.regime?.signals?.map((s, i) => (
                <li key={i} className="flex items-center gap-2 text-[13px]">
                  {s.state === "positive" ? (
                    <Check size={14} className="text-bull shrink-0" strokeWidth={2} />
                  ) : (
                    <AlertTriangle size={14} className="text-warn shrink-0" strokeWidth={1.6} />
                  )}
                  <span className={s.state === "positive" ? "text-slate-300" : "text-warn"}>{s.name}</span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel title="Why Deploy? Checklist" testId="why-deploy">
            <ul className="space-y-2">
              {data.why_deploy?.map((c, i) => (
                <li key={i} className="flex items-start gap-2 text-[13px]">
                  {c.passed ? (
                    <Check size={14} className="text-bull shrink-0 mt-0.5" strokeWidth={2} />
                  ) : (
                    <AlertTriangle size={14} className="text-warn shrink-0 mt-0.5" strokeWidth={1.6} />
                  )}
                  <span className={c.passed ? "text-slate-300" : "text-warn"}>{c.check}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        {/* Sectors + breadth */}
        <div className="lg:col-span-7 space-y-4">
          <Panel title="Sector Rotation" testId="sector-rotation">
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={data.sectors} layout="vertical" margin={{ left: 8, right: 24 }}>
                <XAxis type="number" tick={{ fill: "#64748b", fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={92}
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.03)" }}
                  contentStyle={{ background: "#12161d", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 12 }}
                  formatter={(v, n, p) => [`${fmtPct(v)} · ${p.payload.leader}`, "Change"]}
                />
                <Bar dataKey="change_pct" radius={[0, 2, 2, 0]}>
                  {data.sectors?.map((s, i) => (
                    <Cell key={i} fill={s.change_pct >= 0 ? "#10b981" : "#ef4444"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </Panel>

          <div className="grid grid-cols-2 gap-4">
            <Panel title="Market Breadth" testId="breadth">
              <div className="flex items-center gap-2 mb-3">
                <div className="flex-1 h-2 rounded-full overflow-hidden flex">
                  <div className="bg-[var(--sem-green)]" style={{ width: `${(br.advances / (br.advances + br.declines)) * 100}%` }} />
                  <div className="bg-[var(--sem-red)]" style={{ flex: 1 }} />
                </div>
              </div>
              <Row label="Advances" value={fmtNum(br.advances, 0)} tone="bull" />
              <Row label="Declines" value={fmtNum(br.declines, 0)} tone="bear" />
              <Row label="A/D Ratio" value={fmtNum(br.ad_ratio)} />
              <Row label="New Highs" value={fmtNum(br.new_highs, 0)} tone="bull" />
              <Row label="New Lows" value={fmtNum(br.new_lows, 0)} tone="bear" />
            </Panel>

            <Panel title="FII / DII Flows (₹ Cr)" testId="flows">
              <div className="flex items-center gap-2 mb-1">
                {data.flows?.fii_cash >= 0 ? <TrendingUp size={16} className="text-bull" /> : <TrendingDown size={16} className="text-bear" />}
                <span className="text-[11px] text-slate-500 uppercase tracking-wider">FII Cash</span>
              </div>
              <div className={`font-mono text-xl mb-4 ${changeColor(data.flows?.fii_cash)}`}>
                {fmtNum(data.flows?.fii_cash, 1)}
              </div>
              <div className="flex items-center gap-2 mb-1">
                {data.flows?.dii_cash >= 0 ? <TrendingUp size={16} className="text-bull" /> : <TrendingDown size={16} className="text-bear" />}
                <span className="text-[11px] text-slate-500 uppercase tracking-wider">DII Cash</span>
              </div>
              <div className={`font-mono text-xl ${changeColor(data.flows?.dii_cash)}`}>
                {fmtNum(data.flows?.dii_cash, 1)}
              </div>
            </Panel>
          </div>
        </div>
      </div>
    </div>
  );
}

export const PageHeader = ({ title, subtitle, action }) => (
  <div className="flex items-end justify-between mb-4 stagger-in">
    <div>
      <h1 className="text-2xl font-medium tracking-tight text-white">{title}</h1>
      {subtitle && <p className="text-[13px] text-slate-500 mt-0.5">{subtitle}</p>}
    </div>
    {action}
  </div>
);

const IndexCard = ({ label, q, inverse, testId }) => {
  const chg = q?.change_pct ?? 0;
  const good = inverse ? chg < 0 : chg > 0;
  return (
    <div className="bg-[var(--bg-card)] p-4" data-testid={testId}>
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className="flex items-baseline gap-3">
        <span className="font-mono text-2xl font-semibold text-white tabular-nums">{fmtNum(q?.value)}</span>
        <span className={`font-mono text-sm ${good ? "text-bull" : "text-bear"} tabular-nums`}>{fmtPct(chg)}</span>
      </div>
      {q?.state && <div className="text-[11px] text-slate-500 mt-1">State · {q.state}</div>}
    </div>
  );
};

const Row = ({ label, value, tone = "default" }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear" }[tone];
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-white/[0.04] last:border-0">
      <span className="text-[12px] text-slate-400">{label}</span>
      <span className={`font-mono text-[13px] tabular-nums ${toneCls}`}>{value}</span>
    </div>
  );
};
