import { useQuery } from "@tanstack/react-query";
import { useParams, Link } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, fmtINR } from "../lib/format";
import { Panel } from "../components/Panel";
import { LivePrice } from "../components/LivePrice";
import {
  ComposedChart,
  Area,
  Bar,
  Cell,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { ArrowLeft, Sparkles, Target, ShieldAlert, Lightbulb, SearchX } from "lucide-react";

const riskTone = {
  Low: { cls: "decision-go", label: "LOW RISK" },
  Medium: { cls: "decision-cautious", label: "MEDIUM RISK" },
  High: { cls: "decision-nogo", label: "HIGH RISK" },
};

function CloseTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const c = payload[0].payload || {};
  return (
    <div className="rounded-sm border border-white/10 bg-[#12161d] px-3 py-2 shadow-lg" data-testid="close-tooltip">
      <div className="text-[11px] text-slate-400 mb-1">{c.date}</div>
      <div className="flex items-center justify-between gap-6">
        <span className="text-[10px] uppercase tracking-wider text-slate-500">Close</span>
        <span className="font-mono text-[12px] tabular-nums text-slate-100">{fmtNum(c.close)}</span>
      </div>
    </div>
  );
}

export default function StockWorkspace() {
  const { symbol } = useParams();
  const { data, isLoading } = useQuery({ queryKey: ["stock", symbol], queryFn: () => endpoints.stock(symbol) });

  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  // Honest "not in today's scan" state — never fabricate a workspace.
  if (data.error) {
    return (
      <div className="p-4 min-h-full" data-testid="stock-workspace">
        <div className="flex items-center gap-4 mb-6">
          <Link to="/screener" className="text-slate-500 hover:text-slate-200 transition-colors" data-testid="back-link">
            <ArrowLeft size={18} strokeWidth={1.5} />
          </Link>
          <h1 className="font-mono text-2xl font-semibold text-white tracking-tight">{data.symbol || symbol}</h1>
        </div>
        <div className="terminal-panel p-10 flex flex-col items-center justify-center text-center gap-3" data-testid="stock-empty">
          <SearchX size={30} className="text-slate-600" strokeWidth={1.4} />
          <p className="text-[14px] text-slate-300 max-w-md">{data.error}</p>
          <Link to="/screener" className="text-[13px] accent-cyan hover:underline mt-1">← Back to Screener</Link>
        </div>
      </div>
    );
  }

  const tp = data.trade_plan || {};
  const sb = data.score_breakdown || {};
  const breakdown = [
    { name: "Trend", value: sb.trend },
    { name: "ADX", value: sb.adx },
    { name: "Rel Str", value: sb.rel_strength },
    { name: "RSI", value: sb.momentum },
    { name: "Volume", value: sb.volume },
  ];
  const risk = riskTone[data.risk_level] || { cls: "decision-cautious", label: (data.risk_level || "—") };

  return (
    <div className="p-4 min-h-full" data-testid="stock-workspace">
      {/* Header */}
      <div className="flex items-center justify-between mb-4 stagger-in">
        <div className="flex items-center gap-4">
          <Link to="/screener" className="text-slate-500 hover:text-slate-200 transition-colors" data-testid="back-link">
            <ArrowLeft size={18} strokeWidth={1.5} />
          </Link>
          <div>
            <div className="flex items-center gap-3">
              <h1 className="font-mono text-2xl font-semibold text-white tracking-tight">{data.symbol}</h1>
              <span className="text-[11px] text-slate-500 border border-white/[0.08] px-2 py-0.5 rounded-sm uppercase tracking-wider">{data.sector}</span>
              {data.setup_full && data.setup_full !== "—" && (
                <span className="text-[11px] accent-cyan border border-[var(--accent-cyan)]/25 px-2 py-0.5 rounded-sm">{data.setup_full}</span>
              )}
            </div>
            <p className="text-[13px] text-slate-500 mt-0.5">{data.name}</p>
          </div>
        </div>
        <div className="flex items-center gap-6">
          <div className="text-right">
            <div className="font-mono text-2xl font-semibold tabular-nums"><LivePrice symbol={data.symbol} decimals={2} /></div>
            {data.change_pct != null && (
              <div className={`font-mono text-sm ${data.change_pct >= 0 ? "text-bull" : "text-bear"} tabular-nums`}>{fmtPct(data.change_pct)}</div>
            )}
          </div>
          <Link
            to={`/ai-research?symbol=${data.symbol}`}
            className="flex items-center gap-2 px-3 h-9 border border-[var(--accent-violet)]/30 text-[var(--accent-violet)] hover:bg-[var(--accent-violet)]/[0.06] rounded-sm text-[13px] transition-colors"
            data-testid="research-cta"
          >
            <Sparkles size={14} strokeWidth={1.6} /> AI Research
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Chart + breakdown */}
        <div className="lg:col-span-8 space-y-4">
          <Panel title="Close · 30 Sessions" testId="price-chart" action={<span className="font-mono text-[11px] text-slate-500">ADX {fmtNum(data.adx, 1)} · RSI {fmtNum(data.rsi, 1)}</span>}>
            {data.ohlc && (data.ohlc.open != null || data.ohlc.close != null) && (
              <div className="flex flex-wrap items-center gap-x-5 gap-y-1 mb-3 pb-3 border-b border-white/[0.06]" data-testid="today-ohlc">
                <span className="text-[10px] tracking-[0.16em] uppercase text-slate-500">Latest Session</span>
                <OHLCItem label="O" value={data.ohlc.open} />
                <OHLCItem label="H" value={data.ohlc.high} tone="text-bull" />
                <OHLCItem label="L" value={data.ohlc.low} tone="text-bear" />
                <OHLCItem label="C" value={data.ohlc.close} />
              </div>
            )}
            {data.candles && data.candles.length ? (
              <ResponsiveContainer width="100%" height={300}>
                <ComposedChart data={data.candles} margin={{ left: 4, right: 8, top: 4 }}>
                  <defs>
                    <linearGradient id="closeFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#00e5cc" stopOpacity={0.24} />
                      <stop offset="100%" stopColor="#00e5cc" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
                  <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} minTickGap={30} />
                  <YAxis
                    domain={["auto", "auto"]}
                    tick={{ fill: "#64748b", fontSize: 10 }}
                    axisLine={false}
                    tickLine={false}
                    width={54}
                    tickFormatter={(v) => fmtNum(v, 0)}
                  />
                  <Tooltip cursor={{ stroke: "rgba(255,255,255,0.14)" }} content={<CloseTooltip />} />
                  <Area type="monotone" dataKey="close" stroke="#00e5cc" strokeWidth={1.6} fill="url(#closeFill)" />
                </ComposedChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-[200px] flex items-center justify-center text-[13px] text-slate-500">No price history in snapshot</div>
            )}
          </Panel>

          <Panel title={`Score Breakdown · ${data.score}/100`} testId="score-breakdown" action={<span className="font-mono text-[11px] text-slate-400">Confidence {fmtNum(data.confidence, 0)}%</span>}>
            <ResponsiveContainer width="100%" height={200}>
              <ComposedChart data={breakdown} margin={{ left: 4, right: 8 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} width={28} />
                <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} contentStyle={{ background: "#12161d", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 12 }} />
                <Bar dataKey="value" radius={[2, 2, 0, 0]} maxBarSize={54} isAnimationActive={false}>
                  {breakdown.map((b, i) => (
                    <Cell key={i} fill={b.value == null ? "rgba(148,163,184,0.18)" : "rgba(0,229,204,0.55)"} />
                  ))}
                </Bar>
              </ComposedChart>
            </ResponsiveContainer>
          </Panel>
        </div>

        {/* Trade plan side panel */}
        <div className="lg:col-span-4 space-y-4">
          <section className="terminal-panel" data-testid="trade-plan">
            <header className="flex items-center justify-between px-4 h-9 border-b border-white/[0.06]">
              <div className="flex items-center gap-2">
                <Target size={14} className="accent-cyan" strokeWidth={1.6} />
                <h3 className="text-[11px] tracking-[0.16em] uppercase font-medium text-slate-400">Trade Plan</h3>
              </div>
              <span className={`px-2 py-0.5 border rounded-sm font-mono text-[11px] font-semibold ${risk.cls}`}>
                {risk.label}
              </span>
            </header>
            <div className="p-4 space-y-1">
              <PlanRow label="Entry Zone" value={`${fmtINR(tp.entry_low)} – ${fmtINR(tp.entry_high)}`} tone="cyan" />
              <PlanRow label="Stop Loss" value={fmtINR(tp.stop)} tone="bear" />
              <PlanRow label="Target 1" value={fmtINR(tp.target1)} tone="bull" />
              <PlanRow label="Target 2" value={fmtINR(tp.target2)} tone="bull" />
              {tp.target3 > 0 && <PlanRow label="Target 3" value={fmtINR(tp.target3)} tone="bull" />}
              <div className="my-2 border-t border-white/[0.06]" />
              <PlanRow label="Quantity" value={fmtNum(tp.qty, 0)} />
              <PlanRow label="Capital" value={fmtINR(tp.capital_deployed, { compact: true })} />
              <PlanRow label="Risk Amount" value={fmtINR(tp.risk_amount, { compact: true })} tone="warn" />
              <PlanRow label="Risk : Reward" value={`1 : ${fmtNum(tp.rr_ratio, 1)}`} tone="cyan" />
              <div className="my-2 border-t border-white/[0.06]" />
              {data.ret_1m != null && (
                <PlanRow label="1M Return" value={fmtPct(data.ret_1m)} tone={data.ret_1m >= 0 ? "bull" : "bear"} />
              )}
              {data.vol_ratio != null && (
                <PlanRow label="Volume vs Avg" value={`${fmtNum(data.vol_ratio, 1)}×`} />
              )}
              {data.expected_holding_days != null && (
                <PlanRow label="Est. Hold" value={`${fmtNum(data.expected_holding_days, 0)} days`} />
              )}
              {data.ipo_age_days != null && (
                <PlanRow label="IPO Age" value={`${fmtNum(data.ipo_age_days, 0)} days`} />
              )}
            </div>
          </section>

          <Panel title="Why This Setup" testId="thesis">
            {data.thesis && data.thesis.length ? (
              <ul className="space-y-2">
                {data.thesis.map((t, i) => (
                  <li key={i} className="flex items-start gap-2 text-[12px] text-slate-300">
                    <Lightbulb size={13} className="accent-cyan shrink-0 mt-0.5" strokeWidth={1.5} />
                    <span>{t}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[12px] text-slate-500">No thesis available for this symbol.</p>
            )}
          </Panel>

          <Panel title="Key Risks" testId="risks">
            {data.risks && data.risks.length ? (
              <ul className="space-y-2">
                {data.risks.map((r, i) => (
                  <li key={i} className="flex items-start gap-2 text-[12px] text-slate-400">
                    <ShieldAlert size={13} className="text-warn shrink-0 mt-0.5" strokeWidth={1.5} />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[12px] text-slate-500">No specific risks flagged.</p>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}

const PlanRow = ({ label, value, tone = "default" }) => {
  const toneCls = { default: "text-white", bull: "text-bull", bear: "text-bear", warn: "text-warn", cyan: "accent-cyan" }[tone];
  return (
    <div className="flex items-center justify-between py-1.5">
      <span className="text-[12px] text-slate-400">{label}</span>
      <span className={`font-mono text-[13px] tabular-nums font-medium ${toneCls}`}>{value}</span>
    </div>
  );
};

const OHLCItem = ({ label, value, tone = "text-slate-200" }) => (
  <span className="flex items-baseline gap-1.5">
    <span className="text-[10px] uppercase text-slate-500 font-medium">{label}</span>
    <span className={`font-mono text-[13px] tabular-nums ${value != null ? tone : "text-slate-600"}`}>
      {value != null ? fmtNum(value, 2) : "—"}
    </span>
  </span>
);
