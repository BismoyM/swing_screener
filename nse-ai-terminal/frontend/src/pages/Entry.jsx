import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";
import { RetiredBanner } from "../components/RetiredBanner"; // ai_assisted: true
import { LivePrice } from "../components/LivePrice";

const signalTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("AGGRESS") || u.includes("BUY")) return "text-bull";
  if (u.includes("CAUTIOUS") || u.includes("SELECT")) return "text-warn";
  if (u.includes("AVOID") || u.includes("NO")) return "text-bear";
  return "text-white";
};

function EntryCard({ c, onClick, accent }) {
  return (
    <div onClick={onClick} className="terminal-panel p-3 cursor-pointer hover:bg-[var(--bg-elevated)] transition-colors" data-testid={`entry-card-${c.symbol}`}>
      <div className="flex items-start justify-between mb-2">
        <div>
          <div className="font-mono text-[14px] text-white font-semibold">{c.symbol}</div>
          <div className="text-[10px] text-slate-500 truncate max-w-[130px]">{c.name || c.sector}</div>
        </div>
        <div className="text-right">
          <div className={`font-mono text-[15px] font-semibold ${accent}`}>{c.score}</div>
          <div className="text-[9px] tracking-[0.14em] uppercase text-slate-500">score</div>
        </div>
      </div>
      <div className="grid grid-cols-3 gap-1.5 text-[11px] mb-2">
        <Mini label="Price" value={<LivePrice symbol={c.symbol} />} />
        <Mini label="R:R" value={`${fmtNum(c.rr_ratio, 1)}`} tone="text-bull" />
        <Mini label="Conf" value={`${c.confidence_pct}%`} />
      </div>
      <div className="flex items-center justify-between text-[10px] font-mono border-t border-white/[0.06] pt-2">
        <span className="text-slate-500">Zone <span className="text-slate-300">{fmtNum(c.zone_low)}–{fmtNum(c.zone_high)}</span></span>
      </div>
      <div className="flex items-center justify-between text-[10px] font-mono mt-1">
        <span className="text-bear">SL {fmtNum(c.stop)}</span>
        <span className="text-bull">T1 {fmtNum(c.target_1)}</span>
        <span className="text-slate-400">ADX {fmtNum(c.adx, 0)}</span>
        <span className="text-slate-400">RSI {fmtNum(c.rsi, 0)}</span>
      </div>
    </div>
  );
}

const Mini = ({ label, value, tone = "text-slate-200" }) => (
  <div className="bg-white/[0.03] rounded-sm px-1.5 py-1">
    <div className="text-[8px] tracking-[0.12em] uppercase text-slate-600">{label}</div>
    <div className={`font-mono text-[12px] ${tone}`}>{value}</div>
  </div>
);

export default function Entry() {
  const navigate = useNavigate();
  const { data, isLoading, isFetching, refetch, dataUpdatedAt } = useQuery({ queryKey: ["entry"], queryFn: endpoints.entry });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const updatedLabel = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "—";

  const headerAction = (
    <div className="flex items-center gap-3">
      <span className="text-[10px] tracking-[0.14em] uppercase text-slate-500" data-testid="entry-updated">Updated {updatedLabel}</span>
      <button
        onClick={() => refetch()}
        disabled={isFetching}
        title="Refresh entry zones from backend"
        className="flex items-center gap-1.5 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[11px] text-slate-300 hover:bg-[var(--bg-elevated)] transition-colors disabled:opacity-60 disabled:cursor-wait"
        data-testid="entry-refresh"
      >
        <RefreshCw size={12} className={isFetching ? "animate-spin" : ""} /> Refresh
      </button>
    </div>
  );

  return (
    <div className="p-4 min-h-full" data-testid="entry-page">
      <PageHeader title="Swing Entry (retired)" subtitle="Confirmed entry zones · sized by regime" action={headerAction} />
      <RetiredBanner>Retired: swing entries are off. Zones shown for reference only.</RetiredBanner>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-4">
        <div className="lg:col-span-8 terminal-panel p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-1">Entry Directive</div>
              <div className={`text-2xl font-semibold ${signalTone(data.signal)}`}>{data.signal}</div>
            </div>
            <div className="text-right">
              <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-1">Position Size</div>
              <div className="font-mono text-2xl font-semibold accent-cyan">{data.sizing_pct}%</div>
            </div>
          </div>
          <div className="h-1.5 bg-white/[0.05] rounded-full overflow-hidden mb-3">
            <div className="h-full bg-[var(--accent-cyan)]" style={{ width: `${data.sizing_pct}%` }} />
          </div>
          <p className="text-[13px] text-slate-400 leading-relaxed">{data.reason}</p>
        </div>
        <div className="lg:col-span-4 grid grid-cols-1 gap-4">
          <div className="terminal-panel p-4">
            <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-1">NIFTY 50</div>
            <div className="font-mono text-2xl font-semibold text-white">{fmtNum(data.nifty?.price, 0)}</div>
            <div className={`font-mono text-[13px] ${data.nifty?.chg_pct >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(data.nifty?.chg_pct)}</div>
          </div>
          <div className="grid grid-cols-3 gap-px bg-white/[0.06] border border-white/[0.08]">
            <CountCell label="Would-be ready" value={data.counts?.ready} tone="text-bull" />
            <CountCell label="Wait" value={data.counts?.wait} tone="text-warn" />
            <CountCell label="Watch" value={data.counts?.watch} tone="text-slate-300" />
          </div>
        </div>
      </div>

      <Panel title={`Would-be ready · ${data.entry_ready?.length}`} testId="entry-ready">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
          {data.entry_ready?.map((c) => (
            <EntryCard key={c.symbol} c={c} accent="text-bull" onClick={() => navigate(`/stock/${c.symbol}`)} />
          ))}
        </div>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mt-4">
        <Panel title={`Wait · ${data.wait?.length}`} testId="entry-wait">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.wait?.map((c) => (
              <EntryCard key={c.symbol} c={c} accent="text-warn" onClick={() => navigate(`/stock/${c.symbol}`)} />
            ))}
          </div>
        </Panel>
        <Panel title={`Watch · ${data.watch?.length}`} testId="entry-watch">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.watch?.map((c) => (
              <EntryCard key={c.symbol} c={c} accent="accent-violet" onClick={() => navigate(`/stock/${c.symbol}`)} />
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}

const CountCell = ({ label, value, tone }) => (
  <div className="bg-[var(--bg-card)] p-4 text-center">
    <div className={`font-mono text-2xl font-semibold ${tone}`}>{value ?? 0}</div>
    <div className="text-[10px] tracking-[0.14em] uppercase text-slate-500 mt-1">{label}</div>
  </div>
);
