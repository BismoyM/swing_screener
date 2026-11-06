import { useMemo, useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, changeColor } from "../lib/format";
import { PageHeader } from "./Market";
import { RetiredBanner } from "../components/RetiredBanner"; // ai_assisted: true
import { Zap } from "lucide-react";
import { useLivePrice } from "../lib/useLivePrice";

const tierMeta = {
  CRITICAL: { dot: "bg-[var(--bear)]", text: "text-bear", label: "CRITICAL", order: 0 },
  HIGH: { dot: "bg-[var(--warn)]", text: "text-warn", label: "HIGH", order: 1 },
  MEDIUM: { dot: "bg-slate-500", text: "text-slate-300", label: "MEDIUM", order: 2 },
};

const lifetimeTone = {
  NEW: "text-bull border-[var(--bull)]/40 bg-[var(--bull)]/[0.08]",
  ACTIVE: "text-warn border-[var(--warn)]/40",
  EXPIRED: "text-slate-500 border-white/[0.12]",
};

const SORTS = ["Score", "Time", "Move", "Vol"];

function Kpi({ label, value, tone }) {
  return (
    <div className="terminal-panel px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`font-mono text-[20px] font-semibold tabular-nums mt-0.5 ${tone}`}>{value}</div>
    </div>
  );
}

export default function Alerts() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["alerts"], queryFn: endpoints.alerts });
  const [tier, setTier] = useState("All");
  const [lifetime, setLifetime] = useState("All");
  const [sort, setSort] = useState("Score");

  const livePrices = useLivePrice();
  const all = data?.alerts || [];
  const kpis = data?.kpis || {};
  const isDemo = data?.source === "demo";

  const rows = useMemo(() => {
    let r = all.slice();
    if (tier !== "All") r = r.filter((a) => a.tier === tier);
    if (lifetime !== "All") r = r.filter((a) => a.lifetime === lifetime);
    const cmp = {
      Score: (a, b) =>
        (tierMeta[a.tier]?.order ?? 3) - (tierMeta[b.tier]?.order ?? 3) || (b.score || 0) - (a.score || 0),
      Time: (a, b) => (a.age_min || 0) - (b.age_min || 0),
      Move: (a, b) => Math.abs(b.price_chg || 0) - Math.abs(a.price_chg || 0),
      Vol: (a, b) => (b.vol_ratio || 0) - (a.vol_ratio || 0),
    };
    return r.sort(cmp[sort] || cmp.Score);
  }, [all, tier, lifetime, sort]);

  const scoreColor = (s) => (s >= 75 ? "text-bear" : s >= 50 ? "text-warn" : "text-slate-300");

  return (
    <div className="p-4 min-h-full" data-testid="alerts-page">
      <PageHeader
        title="Volume Spike Alerts"
        subtitle="Logged volume spikes (history)"
        action={
          <div className="flex items-center gap-2">
            {isDemo && (
              <span className="px-2 h-7 inline-flex items-center border border-[var(--warn)]/40 text-[var(--warn)] rounded-sm text-[10px] font-mono uppercase tracking-wider">
                Demo Data
              </span>
            )}
            {data?.log_date && (
              <span className="px-2.5 h-7 inline-flex items-center gap-1.5 border border-white/[0.08] rounded-sm text-[11px] font-mono text-slate-400">
                <Zap size={12} className="accent-cyan" strokeWidth={1.6} />
                Log {data.log_date}
              </span>
            )}
          </div>
        }
      />
      <RetiredBanner>Retired: volume-spike alerting disabled (no edge found). History only.</RetiredBanner>

      {/* KPI strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 mb-4" data-testid="alerts-kpis">
        <Kpi label="🔴 Critical" value={kpis.critical ?? "—"} tone="text-bear" />
        <Kpi label="🟠 High" value={kpis.high ?? "—"} tone="text-warn" />
        <Kpi label="🟡 Medium" value={kpis.medium ?? "—"} tone="text-slate-300" />
        <Kpi label="🆕 New" value={kpis.new ?? "—"} tone="text-bull" />
        <Kpi label="Total Today" value={kpis.total ?? "—"} tone="text-white" />
      </div>

      {/* Filters */}
      <div className="flex items-center gap-4 mb-3 flex-wrap text-[11px]">
        <FilterGroup label="Tier" options={["All", "CRITICAL", "HIGH", "MEDIUM"]} value={tier} onChange={setTier} />
        <FilterGroup
          label="Lifetime"
          options={["All", "NEW", "ACTIVE", "EXPIRED"]}
          value={lifetime}
          onChange={setLifetime}
        />
        <FilterGroup label="Sort" options={SORTS} value={sort} onChange={setSort} />
      </div>

      {isLoading ? (
        <div className="space-y-px">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="h-11 terminal-panel animate-pulse" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <div className="terminal-panel p-10 text-center" data-testid="alerts-empty">
          <div className="text-[28px] mb-2">🚨</div>
          <div className="text-[14px] text-slate-300 font-medium">No alerts logged yet today</div>
          <div className="text-[12px] text-slate-500 mt-1">
            The engine scans NSE+BSE every 10 minutes during market hours.
          </div>
        </div>
      ) : (
        <div className="terminal-panel overflow-hidden" data-testid="alerts-table">
          <table className="w-full border-collapse">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider text-slate-500 border-b border-white/[0.06]">
                <th className="px-3 py-2 text-left font-medium">Tier</th>
                <th className="px-3 py-2 text-left font-medium">Symbol</th>
                <th className="px-3 py-2 text-right font-medium">Price</th>
                <th className="px-3 py-2 text-right font-medium">Move</th>
                <th className="px-3 py-2 text-right font-medium">Vol×</th>
                <th className="px-3 py-2 text-right font-medium">Volume</th>
                <th className="px-3 py-2 text-right font-medium">Score</th>
                <th className="px-3 py-2 text-right font-medium">Age</th>
                <th className="px-3 py-2 text-right font-medium">State</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => {
                const t = tierMeta[a.tier] || tierMeta.MEDIUM;
                return (
                  <tr
                    key={a.id}
                    onClick={() => a.symbol && navigate(`/stock/${a.symbol}`)}
                    data-testid={`alert-${a.id}`}
                    className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2">
                      <span className="inline-flex items-center gap-1.5">
                        <span className={`w-2 h-2 rounded-full ${t.dot}`} />
                        <span className={`font-mono text-[10px] ${t.text}`}>{t.label}</span>
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <span className="font-mono text-[13px] text-white font-medium">{a.symbol}</span>
                      {a.exchange && <span className="ml-1.5 text-[9px] text-slate-600 font-mono">{a.exchange}</span>}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[13px] text-slate-200 tabular-nums">
                      <LiveAlertPrice sym={a.symbol} fallback={a.price} livePrices={livePrices} />
                    </td>
                    <td
                      className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${changeColor(
                        liveChg(a, livePrices) ?? a.price_chg,
                      )}`}
                    >
                      {fmtPct(liveChg(a, livePrices) ?? a.price_chg)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] accent-cyan tabular-nums">
                      {fmtNum(a.vol_ratio, 1)}×
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[11px] text-slate-400 tabular-nums">
                      {a.volume ? a.volume.toLocaleString("en-IN") : "—"}
                    </td>
                    <td
                      className={`px-3 py-2 text-right font-mono text-[13px] font-medium tabular-nums ${scoreColor(
                        a.score,
                      )}`}
                    >
                      {a.score ?? "—"}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[11px] text-slate-500 tabular-nums">
                      {a.age_label || "—"}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <span
                        className={`px-1.5 py-0.5 border rounded-sm font-mono text-[9px] uppercase tracking-wider ${
                          lifetimeTone[a.lifetime] || "text-slate-500 border-white/[0.12]"
                        }`}
                      >
                        {a.lifetime}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// Returns live day-change % using WS ltp + stored prev_close; null if unavailable.
function liveChg(alert, prices) {
  const ltp = prices[alert.symbol];
  const pc = alert.prev_close;
  if (ltp == null || !pc) return null;
  return ((ltp - pc) / pc) * 100;
}

// Price cell with tick-flash animation + persistent green/red color.
function LiveAlertPrice({ sym, fallback, livePrices }) {
  const ltp = livePrices[sym] ?? null;
  const elRef = useRef(null);
  const prevRef = useRef(null);
  const [dir, setDir] = useState(null);

  useEffect(() => {
    if (ltp === null) return;
    const prev = prevRef.current;
    prevRef.current = ltp;
    if (prev === null || prev === ltp) return;
    const isUp = ltp > prev;
    setDir(isUp ? "up" : "down");
    if (elRef.current) {
      const cls = isUp ? "tick-up" : "tick-down";
      const el = elRef.current;
      el.classList.remove("tick-up", "tick-down");
      void el.offsetWidth;
      el.classList.add(cls);
      const t = setTimeout(() => el.classList.remove(cls), 400);
      return () => clearTimeout(t);
    }
  }, [ltp]);

  const priceCls = dir === "up" ? "text-bull" : dir === "down" ? "text-bear" : "text-slate-200";
  const display = ltp ?? fallback;
  return (
    <span ref={elRef} className={`font-mono tabular-nums ${priceCls}`}>
      {display != null ? fmtNum(display) : "—"}
    </span>
  );
}

function FilterGroup({ label, options, value, onChange }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[10px] uppercase tracking-wider text-slate-600">{label}</span>
      <div className="flex items-center gap-1">
        {options.map((o) => (
          <button
            key={o}
            onClick={() => onChange(o)}
            data-testid={`filter-${label}-${o}`}
            className={`px-2 h-7 text-[11px] font-medium border rounded-sm transition-colors ${
              value === o
                ? "border-[var(--accent-cyan)]/40 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/[0.06]"
                : "border-white/[0.08] text-slate-400 hover:text-slate-200"
            }`}
          >
            {o}
          </button>
        ))}
      </div>
    </div>
  );
}
