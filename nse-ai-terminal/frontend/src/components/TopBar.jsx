import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct, changeColor } from "../lib/format";
import { Search, Activity } from "lucide-react";
import { FreshnessPill } from "./FreshnessPill";
import { GlobalSearch } from "./GlobalSearch";
import { useLivePrice } from "../lib/useLivePrice";

export const TopBar = () => {
  const [now, setNow] = useState(new Date());
  const [searchOpen, setSearchOpen] = useState(false);
  const { data: market } = useQuery({
    queryKey: ["market"],
    queryFn: endpoints.market,
    refetchInterval: 15000,
  });
  const livePrices = useLivePrice();

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const handler = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const ist = now.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour12: false });
  const _niftyRest = market?.indices?.nifty50;
  const _niftyLive = livePrices._nifty50;
  const nifty = _niftyLive?.value != null
    ? { value: _niftyLive.value, change_pct: _niftyLive.change_pct }
    : _niftyRest;
  const vix = market?.indices?.vix;
  const session = market?.session;
  const status = market?.market_status || "CLOSED";
  const STATUS_MAP = {
    OPEN: { label: "Open", dot: "green" },
    LIVE: { label: "Open", dot: "green" },
    PRE_OPEN: { label: "Pre-Open", dot: "amber" },
    AFTER_HOURS: { label: "Closed", dot: "amber" },
    WEEKEND: { label: "Weekend", dot: "amber" },
    HOLIDAY: { label: "Holiday", dot: "amber" },
    CLOSED: { label: "Closed", dot: "red" },
  };
  // ai_assisted: true — compact status labels (dot + one word)
  const st = STATUS_MAP[status] || STATUS_MAP.CLOSED;

  return (
    <>
      <header
        className="flex items-center h-12 px-4 border-b border-white/[0.08] bg-[var(--bg-base)] shrink-0"
        data-testid="top-bar"
      >
        <div className="flex items-center gap-3 pr-6 border-r border-white/[0.06]">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 flex items-center justify-center bg-[var(--accent-cyan)]/10 border border-[var(--accent-cyan)]/30 rounded-sm">
              <Activity size={13} className="text-[var(--accent-cyan)]" strokeWidth={2} />
            </div>
            <span className="text-[13px] tracking-[0.14em] font-medium text-white">TRADING AI TERMINAL</span>
          </div>
        </div>

        <div className="flex items-center gap-6 px-6 border-r border-white/[0.06] h-full">
          <MarketStat label="NIFTY 50" value={nifty?.value} change={nifty?.change_pct} testId="stat-nifty" />
          <MarketStat label="VIX" value={vix?.value} change={vix?.change_pct} testId="stat-vix" small />
        </div>

        <div className="flex-1" />

        <button
          onClick={() => setSearchOpen(true)}
          data-testid="global-search-trigger"
          className="flex items-center gap-2 px-3 h-8 border border-white/[0.08] hover:border-white/[0.14] rounded-sm text-xs text-slate-400 hover:text-slate-200 transition-colors mr-4"
        >
          <Search size={13} strokeWidth={1.5} />
          <span>Search</span>
          <kbd className="ml-2 font-mono text-[10px] text-slate-500 border border-white/[0.08] px-1 rounded-sm">⌘K</kbd>
        </button>

        <FreshnessPill isLive={session?.is_live} ageStr={market?.data_age_str} />

        <div className="flex items-center gap-2 pl-4 ml-4 border-l border-white/[0.06]">
          <span className={`freshness-dot ${st.dot}`}></span>
          <span className="text-[11px] font-medium tracking-[0.14em] text-slate-300 uppercase" data-testid="market-status">
            {st.label}
          </span>
        </div>

        <div className="pl-4 ml-4 border-l border-white/[0.06] font-mono text-[13px] tabular-nums text-slate-300" data-testid="ist-clock">
          {ist} IST
        </div>
      </header>
      <GlobalSearch open={searchOpen} onOpenChange={setSearchOpen} />
    </>
  );
};

const MarketStat = ({ label, value, change, small, testId }) => {
  const cls = changeColor(change ?? 0);
  return (
    <div className="flex items-center gap-3" data-testid={testId}>
      <span className="text-[10px] tracking-[0.18em] text-slate-500 uppercase">{label}</span>
      <span className={`font-mono ${small ? "text-[12px]" : "text-[13px]"} font-medium text-white tabular-nums`}>
        {fmtNum(value ?? 0)}
      </span>
      <span className={`font-mono ${small ? "text-[10px]" : "text-[11px]"} ${cls} tabular-nums`}>
        {fmtPct(change ?? 0)}
      </span>
    </div>
  );
};
