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
  Layers,
  Activity,
  Briefcase,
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

// ai_assisted: true — clean Home: Market, P5, Options book, My holdings; retired swing signals collapsed.
export default function Overview() {
  const { data, isLoading } = useQuery({ queryKey: ["home"], queryFn: endpoints.home });
  const { data: p5 } = useQuery({ queryKey: ["paper-p5"], queryFn: endpoints.paperP5, refetchInterval: 60000 });
  const { data: opt } = useQuery({ queryKey: ["paperOptions"], queryFn: endpoints.paperOptions, refetchInterval: 60000 });
  const { data: pf } = useQuery({ queryKey: ["portfolio"], queryFn: endpoints.portfolio });

  if (isLoading || !data) return <LoadingState />;

  const cap = data.capital || {};
  const istHour = Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata", hour: "2-digit", hour12: false }));
  const greeting = istHour < 12 ? "Good morning" : istHour < 17 ? "Good afternoon" : "Good evening";
  const today = new Date().toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", weekday: "long", day: "numeric", month: "short", year: "numeric" });

  const p5Live = p5 && p5.source === "live";
  const p5Pnl = p5Live ? p5.pnl : null;
  const optOk = opt && opt.total_value != null;
  const t = pf?.totals || {};
  const mtm = t.open_day_mtm ?? t.open_mtm;

  return (
    <div className="p-4 grid-lines min-h-full" data-testid="overview-page">
      {/* Header */}
      <div className="mb-4 stagger-in">
        <h1 className="text-2xl font-medium tracking-tight text-white">{greeting}, Trader</h1>
        <div className="text-[11px] text-slate-500 mt-1">{today}</div>
      </div>

      {/* KPI grid */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-px bg-white/[0.06] border border-white/[0.08] mb-4 stagger-in">
        <Kpi
          icon={TrendingUp}
          label="Market"
          value={data.market_regime}
          hint={data.regime_score != null ? `Regime score ${data.regime_score}/100` : undefined}
          tone="bull"
          testId="kpi-regime"
          bar={data.regime_score ?? undefined}
          to="/market"
        />
        <Kpi
          icon={Layers}
          label="P5 Strategy"
          value={p5Live && p5Pnl != null ? fmtINR(p5Pnl, { compact: true, sign: true }) : "—"}
          hint={
            p5Live
              ? `${p5.momentum?.regime || "—"} · ${(p5.momentum?.holdings || []).length} stocks · ${(p5.condor?.open || []).length} condor open`
              : "P5 ledgers unavailable"
          }
          tone={p5Live && p5Pnl != null ? (p5Pnl >= 0 ? "bull" : "bear") : "default"}
          testId="home-p5"
          to="/paper?tab=P5%20Strategy"
        />
        <Kpi
          icon={Activity}
          label="Options Book"
          value={optOk ? fmtINR(opt.total_value, { compact: true }) : "—"}
          hint={optOk ? `${opt.return_pct != null ? fmtPct(opt.return_pct) : "—"} · ${opt.open_positions ?? 0} open` : undefined}
          tone="default"
          testId="home-options"
          to="/paper?tab=Options"
        />
        <Kpi
          icon={Briefcase}
          label="My Holdings · Today"
          value={mtm != null ? fmtINR(mtm, { sign: true }) : "—"}
          hint={pf ? `${t.holdings_count ?? 0} holdings · ${t.deployed_pct ?? 0}% deployed` : undefined}
          tone={mtm != null ? (mtm >= 0 ? "bull" : "bear") : "default"}
          testId="home-holdings"
          to="/portfolio"
        />
      </div>

      {/* Main split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-4">
        <div className="lg:col-span-8">
          <section
            className="terminal-panel relative overflow-hidden"
            style={{ background: "var(--bg-ai)" }}
            data-testid="ai-morning-brief"
          >
            <div
              className="absolute inset-0 pointer-events-none"
              style={{ background: "radial-gradient(600px 200px at 12% -10%, rgba(124,107,255,0.12), transparent 70%)" }}
            />
            <header className="relative flex items-center gap-2 px-4 h-10 border-b border-white/[0.06]">
              <Sparkles size={15} className="accent-violet" strokeWidth={1.6} />
              <h3 className="text-[11px] tracking-[0.16em] uppercase font-medium text-slate-300">AI Morning Brief</h3>
            </header>
            <div className="relative p-4">
              <p className="text-sm text-slate-300 leading-relaxed">{data.ai_morning_brief}</p>
            </div>
          </section>
        </div>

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

      {/* Retired swing signals — collapsed, history only */}
      <details data-testid="home-retired" className="terminal-panel">
        <summary className="cursor-pointer select-none px-4 h-10 flex items-center text-[11px] tracking-[0.16em] uppercase text-amber-500/70 hover:text-amber-400">
          Swing signals (retired · history only)
        </summary>
        <div className="p-4 space-y-4 opacity-80">
          <p className="text-[12px] text-slate-500">Vivek / Phase-9 / swing entries are off since 2026-11. Shown for reference.</p>
          <div className="flex flex-wrap items-center gap-3">
            <div className={`flex flex-col px-4 py-2 border rounded-md ${actionTone[data.today_action] || ""}`} data-testid="today-action">
              <span className="text-[10px] tracking-[0.2em] uppercase opacity-70">Today's Action</span>
              <span className="font-mono text-lg font-semibold tracking-tight">{actionLabel[data.today_action] || "—"}</span>
            </div>
            <span className="edge-badge" data-testid="our-edge-count">
              <Zap size={9} className="inline mr-1 -mt-0.5" />
              {data.our_edge_today ?? 0} Our Edge (Phase-9, retired)
            </span>
          </div>
          {data.action_reason && (
            <div>
              <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-1">Action reason</div>
              <p className="text-[13px] text-slate-400 leading-relaxed">{data.action_reason}</p>
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-px bg-white/[0.06] border border-white/[0.08]">
            <Kpi
              icon={Target}
              label="Top Opportunity"
              value={data.top_opportunity?.symbol}
              hint={`Score ${data.top_opportunity?.score ?? "—"} · ${data.top_opportunity?.signal?.replace("_", " ") ?? "—"}`}
              tone="cyan"
              testId="kpi-top"
              to={data.top_opportunity?.symbol ? `/stock/${data.top_opportunity.symbol}` : undefined}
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
          <Panel title="Daily Lesson" testId="daily-lesson">
            <div className="flex gap-3">
              <GraduationCap size={18} className="accent-cyan shrink-0 mt-0.5" strokeWidth={1.5} />
              <p className="text-[13px] text-slate-300 leading-relaxed">{data.daily_lesson}</p>
            </div>
          </Panel>
        </div>
      </details>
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
