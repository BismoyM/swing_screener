import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtINR, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import {
  Sparkles,
  TrendingUp,
  Target,
  Wallet,
  Flame,
  AlertTriangle,
  GraduationCap,
  ArrowUpRight,
  Zap,
} from "lucide-react";

const actionLabel = {
  DEPLOY_CAUTIOUSLY: "DEPLOY CAUTIOUSLY",
  DEPLOY: "DEPLOY",
  WAIT: "WAIT",
  AVOID: "AVOID",
};
const actionTone = {
  DEPLOY_CAUTIOUSLY: "decision-cautious",
  DEPLOY: "decision-go",
  WAIT: "decision-cautious",
  AVOID: "decision-nogo",
};

export default function Overview() {
  const { data, isLoading } = useQuery({ queryKey: ["home"], queryFn: endpoints.home });
  const { data: cfg } = useQuery({ queryKey: ["config"], queryFn: endpoints.config, staleTime: 60000 });

  if (isLoading || !data) return <LoadingState />;

  const cap = data.capital || {};
  const live = cfg ? (cfg.live_enabled ?? cfg.data_source === "live") : false;
  const istHour = Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata", hour: "2-digit", hour12: false }));
  const greeting = istHour < 12 ? "Good morning" : istHour < 17 ? "Good afternoon" : "Good evening";

  return (
    <div className="p-4 grid-lines min-h-full" data-testid="overview-page">
      {/* Header row */}
      <div className="flex items-start justify-between mb-4 stagger-in">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-[10px] tracking-[0.2em] uppercase text-slate-500">Command Center</span>
            <span className={`edge-badge ${live ? "" : "is-demo"}`}>{live ? "Live · Read-only" : "Demo"}</span>
          </div>
          <h1 className="text-2xl font-medium tracking-tight text-white">{greeting}, Trader</h1>
        </div>
        <div className={`flex flex-col items-end px-4 py-2 border rounded-md ${actionTone[data.today_action]}`} data-testid="today-action">
          <span className="text-[10px] tracking-[0.2em] uppercase opacity-70">Today's Action</span>
          <span className="font-mono text-lg font-semibold tracking-tight">{actionLabel[data.today_action]}</span>
        </div>
      </div>

      {/* KPI grid */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4 stagger-in">
        <Kpi
          icon={TrendingUp}
          label="Market Regime"
          value={data.market_regime}
          hint={`Regime score ${data.regime_score}/100`}
          tone="bull"
          testId="kpi-regime"
          bar={data.regime_score}
        />
        <Kpi
          icon={Target}
          label="Top Opportunity"
          value={data.top_opportunity?.symbol}
          hint={`Score ${data.top_opportunity?.score} · ${data.top_opportunity?.signal?.replace("_", " ")}`}
          tone="cyan"
          testId="kpi-top"
          to={`/stock/${data.top_opportunity?.symbol}`}
        />
        <Kpi
          icon={Wallet}
          label="Available Cash"
          value={fmtINR(cap.available_cash, { compact: true, decimals: 2 })}
          hint={`Risk ${cap.risk_per_trade_pct}% · ${fmtINR(cap.max_risk_per_trade, { compact: true, decimals: 2 })}/trade`}
          tone="default"
          testId="kpi-cash"
        />
        <Kpi
          icon={Flame}
          label="Portfolio Heat"
          value={data.portfolio_heat}
          hint={`Deployed ${cap.deployed_pct}% · ${fmtINR(cap.deployed, { compact: true, decimals: 2 })}`}
          tone="bull"
          testId="kpi-heat"
          bar={cap.deployed_pct}
        />
      </div>

      {/* Main split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* AI Morning Brief */}
        <div className="lg:col-span-8 space-y-4">
          <section
            className="terminal-panel relative overflow-hidden"
            style={{ background: "var(--bg-ai)" }}
            data-testid="ai-morning-brief"
          >
            <div
              className="absolute inset-0 pointer-events-none"
              style={{ background: "radial-gradient(600px 200px at 12% -10%, rgba(124,107,255,0.12), transparent 70%)" }}
            />
            <header className="relative flex items-center justify-between px-4 h-10 border-b border-white/[0.06]">
              <div className="flex items-center gap-2">
                <Sparkles size={15} className="accent-violet" strokeWidth={1.6} />
                <h3 className="text-[11px] tracking-[0.16em] uppercase font-medium text-slate-300">AI Morning Brief</h3>
                <span className="ai-badge">GPT · Research</span>
              </div>
              <span className="edge-badge" data-testid="our-edge-count">
                <Zap size={9} className="inline mr-1 -mt-0.5" />
                {data.our_edge_today} Our Edge
              </span>
            </header>
            <div className="relative p-4">
              <p className="text-sm text-slate-300 leading-relaxed">{data.ai_morning_brief}</p>
              <div className="mt-4 pt-4 border-t border-white/[0.06]">
                <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">Action reason</div>
                <p className="text-[13px] text-slate-400 leading-relaxed">{data.action_reason}</p>
              </div>
            </div>
          </section>

          {/* Daily lesson */}
          <Panel title="Daily Lesson" testId="daily-lesson">
            <div className="flex gap-3">
              <GraduationCap size={18} className="accent-cyan shrink-0 mt-0.5" strokeWidth={1.5} />
              <p className="text-[13px] text-slate-300 leading-relaxed">{data.daily_lesson}</p>
            </div>
          </Panel>
        </div>

        {/* Right column */}
        <div className="lg:col-span-4 space-y-4">
          <Panel title="Key Watches" testId="key-watches">
            <ul className="space-y-2.5">
              {data.key_watches?.map((w, i) => (
                <li key={i} className="flex items-start gap-2 text-[13px] text-slate-300">
                  <ArrowUpRight size={13} className="accent-cyan shrink-0 mt-0.5" strokeWidth={1.6} />
                  <span>{w}</span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel title="Warnings" testId="warnings">
            <ul className="space-y-2.5">
              {data.warnings?.map((w, i) => (
                <li key={i} className="flex items-start gap-2 text-[13px]">
                  <AlertTriangle size={13} className="text-warn shrink-0 mt-0.5" strokeWidth={1.6} />
                  <span className="text-slate-300">{w.message}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}

const Kpi = ({ icon: Icon, label, value, hint, tone, testId, to, bar }) => {
  const toneCls = {
    default: "text-white",
    bull: "text-bull",
    bear: "text-bear",
    cyan: "accent-cyan",
    violet: "accent-violet",
  }[tone];
  const inner = (
    <div className="bg-[var(--bg-card)] p-4 h-full hover:bg-[var(--bg-elevated)] transition-colors" data-testid={testId}>
      <div className="flex items-center justify-between mb-3">
        <span className="text-[10px] tracking-[0.18em] uppercase text-slate-500">{label}</span>
        <Icon size={14} className="text-slate-600" strokeWidth={1.5} />
      </div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value ?? "—"}</div>
      {bar !== undefined && (
        <div className="mt-2 h-1 bg-white/[0.06] rounded-full overflow-hidden">
          <div className="h-full bg-[var(--accent-cyan)]" style={{ width: `${Math.min(100, bar)}%` }} />
        </div>
      )}
      {hint && <div className="text-[11px] text-slate-500 mt-2">{hint}</div>}
    </div>
  );
  return to ? <Link to={to}>{inner}</Link> : inner;
};

const LoadingState = () => (
  <div className="p-4 space-y-4">
    <div className="h-16 terminal-panel animate-pulse" />
    <div className="grid grid-cols-4 gap-px">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="h-24 terminal-panel animate-pulse" />
      ))}
    </div>
    <div className="h-64 terminal-panel animate-pulse" />
  </div>
);
