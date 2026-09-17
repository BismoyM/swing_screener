import { useQuery } from "@tanstack/react-query";
import { Clock, RefreshCw } from "lucide-react";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";

const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
const DAY_MS = 86400000;
const monthIdx = (name) => {
  const k = String(name || "").slice(0, 3).toLowerCase();
  return k in MONTHS ? MONTHS[k] : null;
};

// Parse an IPO subscription window ("18-20 August", "30 Aug - 2 Sep",
// "20 August") into open/close Dates (local midnight). Returns nulls when it
// can't parse, so callers safely fall back to the backend-provided status.
function parseWindow(dates, refYear) {
  const s = String(dates || "").replace(/[–—]/g, "-").trim();
  if (!s) return { open: null, close: null };
  const mk = (y, mo, d) => new Date(y, mo, d);
  let m = s.match(/(\d{1,2})\s+([A-Za-z]{3,})\s*-\s*(\d{1,2})\s+([A-Za-z]{3,})/); // cross-month
  if (m) {
    const om = monthIdx(m[2]);
    const cm = monthIdx(m[4]);
    if (om == null || cm == null) return { open: null, close: null };
    return { open: mk(refYear, om, +m[1]), close: mk(cm < om ? refYear + 1 : refYear, cm, +m[3]) };
  }
  m = s.match(/(\d{1,2})\s*-\s*(\d{1,2})\s+([A-Za-z]{3,})/); // same-month range
  if (m) {
    const mo = monthIdx(m[3]);
    if (mo == null) return { open: null, close: null };
    return { open: mk(refYear, mo, +m[1]), close: mk(refYear, mo, +m[2]) };
  }
  m = s.match(/(\d{1,2})\s+([A-Za-z]{3,})/); // single day
  if (m) {
    const mo = monthIdx(m[2]);
    if (mo == null) return { open: null, close: null };
    const d = mk(refYear, mo, +m[1]);
    return { open: d, close: d };
  }
  return { open: null, close: null };
}

// Date-aware status relative to `today` (IST). Falls back to the backend status
// string when the window can't be parsed.
function deriveState(ipo, today) {
  let { open, close } = parseWindow(ipo.dates, today.getFullYear());
  if (!close) return { label: ipo.status || "—", parsed: false, isClosed: false, isLastDay: false, days: null };
  if ((today - close) / DAY_MS > 120) {
    // Viewing near year-end: a window this far "in the past" is really next year.
    close = new Date(close.getFullYear() + 1, close.getMonth(), close.getDate());
    if (open) open = new Date(open.getFullYear() + 1, open.getMonth(), open.getDate());
  }
  const t = today.getTime();
  if (t > close.getTime()) return { label: "Closed", parsed: true, isClosed: true, isLastDay: false, days: null };
  if (t === close.getTime()) return { label: "Last Day", parsed: true, isClosed: false, isLastDay: true, days: 0 };
  if (open && t < open.getTime())
    return { label: "Upcoming", parsed: true, isClosed: false, isLastDay: false, isUpcoming: true, days: Math.round((open - today) / DAY_MS) };
  return { label: "Open", parsed: true, isClosed: false, isLastDay: false, isOpen: true, days: Math.round((close - today) / DAY_MS) };
}

const stateTone = (st) => {
  if (st.isLastDay || st.isUpcoming) return "text-warn";
  if (st.isClosed) return "text-slate-500";
  if (st.isOpen) return "text-bull";
  const u = String(st.label || "").toUpperCase();
  if (u.includes("OPEN") || u.includes("LIVE")) return "text-bull";
  if (u.includes("UPCOMING") || u.includes("SOON")) return "text-warn";
  if (u.includes("CLOSED")) return "text-slate-500";
  return "text-slate-300";
};
const recTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("APPLY") || u.includes("SUBSCRIBE")) return "text-bull bg-[rgba(16,185,129,0.1)]";
  if (u.includes("AVOID")) return "text-bear bg-[rgba(239,68,68,0.1)]";
  return "text-warn bg-[rgba(245,158,11,0.1)]";
};

function IpoCard({ ipo }) {
  const st = ipo._state || { label: ipo.status, parsed: false };
  return (
    <div className="terminal-panel p-3" data-testid={`ipo-${ipo.name}`}>
      <div className="flex items-start justify-between mb-2 gap-2">
        <div className="min-w-0">
          <div className="text-[13px] text-white font-medium truncate">{ipo.name}</div>
          <div className="flex items-center flex-wrap gap-x-1.5 gap-y-1 mt-0.5">
            <span className={`text-[10px] tracking-[0.12em] uppercase ${stateTone(st)}`}>{st.label}</span>
            {st.isLastDay && (
              <span
                className="inline-flex items-center gap-1 text-[9px] font-semibold uppercase tracking-[0.08em] px-1.5 py-0.5 rounded-sm bg-[rgba(245,158,11,0.14)] text-warn border border-[rgba(245,158,11,0.35)]"
                data-testid={`ipo-lastday-${ipo.name}`}
              >
                <Clock size={9} /> Last Day
              </span>
            )}
            {st.isOpen && st.days != null && (
              <span className="text-[9px] text-slate-500">· closes {st.days <= 1 ? "tomorrow" : `in ${st.days}d`}</span>
            )}
            {st.isUpcoming && st.days != null && (
              <span className="text-[9px] text-slate-500">· opens {st.days <= 1 ? "tomorrow" : `in ${st.days}d`}</span>
            )}
          </div>
        </div>
        <span className={`text-[9px] tracking-[0.1em] font-medium px-1.5 py-0.5 rounded-sm shrink-0 ${recTone(ipo.rec)}`}>{ipo.rec}</span>
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
        <Row label="Price Band" value={ipo.price_band} />
        <Row label="Dates" value={ipo.dates} />
        <Row label="GMP" value={`₹${ipo.gmp} (${fmtNum(ipo.gmp_pct, 0)}%)`} tone={ipo.gmp_pct >= 0 ? "text-bull" : "text-bear"} />
        <Row label="Est. Listing" value={`₹${fmtNum(ipo.est_listing, 0)}`} tone="text-bull" />
      </div>
    </div>
  );
}

const Row = ({ label, value, tone = "text-slate-300" }) => (
  <div>
    <div className="text-[9px] tracking-[0.12em] uppercase text-slate-600">{label}</div>
    <div className={`font-mono text-[12px] ${tone}`}>{value}</div>
  </div>
);

export default function IPO() {
  const { data, isLoading, isFetching, refetch, dataUpdatedAt } = useQuery({
    queryKey: ["ipo"],
    queryFn: endpoints.ipo,
    refetchInterval: 60000,
    refetchIntervalInBackground: false,
  });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  // "Today" in IST (the terminal's market timezone), date-only.
  const [ty, tm, td] = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }).split("-").map(Number);
  const today = new Date(ty, tm - 1, td);

  const decorate = (list) => (list || []).map((ipo) => ({ ...ipo, _state: deriveState(ipo, today) }));
  // Drop fully-closed (backdated) IPOs from the open/upcoming grids; a window
  // whose last day is today stays (flagged "Last Day"). Unparseable dates are
  // always kept (fall back to backend status) so real data is never hidden by mistake.
  const mainboard = decorate(data.mainboard).filter((x) => !x._state.isClosed);
  const sme = decorate(data.sme).filter((x) => !x._state.isClosed);
  const hiddenCount =
    ((data.mainboard?.length || 0) - mainboard.length) + ((data.sme?.length || 0) - sme.length);

  // Freshness — this page is a read-only mirror of a 6h-TTL cache. Surface an
  // honest "as of" + Stale pill (mirrors the Radar tab) so "not updated" is
  // explained rather than mysterious. Refresh re-reads the cache; it does not
  // fabricate a fresh upstream scan.
  const stale = !!data.stale;
  const updatedLabel = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "—";
  const headerAction = (
    <div className="flex items-center gap-3">
      {stale && (
        <span
          className="flex items-center gap-1.5 px-2 h-7 rounded-sm text-[10px] tracking-[0.14em] uppercase border border-[rgba(245,158,11,0.30)] bg-[rgba(245,158,11,0.08)] text-warn"
          title={`Mirrored IPO data is from ${data.as_of || "an unknown time"} — older than 6h. This page is a read-only mirror of the swing_screener IPO tracker; GMP + prices refresh upstream (IPO Watch + yfinance), not in the terminal.`}
          data-testid="ipo-stale"
        >
          <span className="freshness-dot amber" /> Stale
        </span>
      )}
      <span className="text-[10px] tracking-[0.14em] uppercase text-slate-500" data-testid="ipo-updated">Checked {updatedLabel}</span>
      <button
        onClick={() => refetch()}
        disabled={isFetching}
        title="Re-read the latest IPO cache (read-only mirror). GMP + listing prices are refreshed in the background from IPO Watch + yfinance, not by the terminal."
        className="flex items-center gap-1.5 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[11px] text-slate-300 hover:bg-[var(--bg-elevated)] transition-colors disabled:opacity-60 disabled:cursor-wait"
        data-testid="ipo-refresh"
      >
        <RefreshCw size={12} className={isFetching ? "animate-spin" : ""} /> Refresh
      </button>
    </div>
  );

  return (
    <div className="p-4 min-h-full" data-testid="ipo-page">
      <PageHeader
        title="IPO Tracker"
        subtitle={`${mainboard.length} mainboard · ${sme.length} SME · GMP & listing intel${hiddenCount ? ` · ${hiddenCount} closed hidden` : ""}${data.as_of ? ` · data ${String(data.as_of).replace("T", " ")}` : ""}`}
        action={headerAction}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-4">
        <Panel title="Mainboard" testId="ipo-mainboard">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {mainboard.map((ipo) => <IpoCard key={ipo.name} ipo={ipo} />)}
          </div>
        </Panel>
        <Panel title="SME" testId="ipo-sme">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {sme.map((ipo) => <IpoCard key={ipo.name} ipo={ipo} />)}
          </div>
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8">
          <Panel title="Recent Listings" className="p-0" testId="ipo-recent">
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <th className="px-3 py-2 text-left font-medium">Company</th>
                  <th className="px-3 py-2 text-right font-medium">IPO Price</th>
                  <th className="px-3 py-2 text-right font-medium">Listing</th>
                  <th className="px-3 py-2 text-right font-medium" title="Last traded price. Primary feed is yfinance; a ⚡ marks prices sourced from Angel One (broker feed) when yfinance can't resolve the ticker. '—' means neither feed could resolve it.">LTP</th>
                  <th className="px-3 py-2 text-right font-medium" title="Current LTP vs IPO price — how the stock is doing now (not the listing-day pop).">Now vs IPO</th>
                  <th className="px-3 py-2 text-right font-medium" title="Gain on listing day = listing price ÷ IPO price. A historical snapshot, not the current price.">Listing Gain</th>
                  <th className="px-3 py-2 text-right font-medium" title="Verdict reflects listing-day performance.">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {data.recent?.map((r) => {
                  const ltp = r.live_price;
                  // Prefer the upstream-computed current gain; otherwise derive it
                  // from LTP vs IPO price (keeps demo/older caches working). Never
                  // invented — only shown when a real LTP exists.
                  const nowVsIpo =
                    r.live_gain_from_ipo != null
                      ? r.live_gain_from_ipo
                      : ltp != null && r.ipo_price
                      ? ((ltp - r.ipo_price) / r.ipo_price) * 100
                      : null;
                  return (
                    <tr key={r.name} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)]">
                      <td className="px-3 py-2 text-left text-[12px] text-white font-medium">
                        {r.name}
                        {r.live_ticker && <span className="ml-1.5 text-[9px] font-mono text-slate-600">{r.live_ticker}</span>}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">₹{fmtNum(r.ipo_price, 0)}</td>
                      <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">₹{fmtNum(r.listing_price, 0)}</td>
                      <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums">
                        {ltp == null ? (
                          <span className="text-slate-600" title="No NSE quote. Checked Angel One's full multi-exchange scrip master and Yahoo Finance — this listing isn't on the NSE feeds this terminal mirrors (usually a BSE-only or SME listing). Shown as '—' rather than guessing a price.">—</span>
                        ) : (
                          <span className="text-slate-100">
                            ₹{fmtNum(ltp)}
                            {r.live_source === "angel" && (
                              <span
                                className="ml-1 text-[8px] text-amber-400/80 align-top"
                                title="Live price via Angel One (broker feed) — this listing's ticker isn't on the primary yfinance feed."
                                data-testid={`ipo-ltp-angel-${r.name}`}
                              >
                                ⚡
                              </span>
                            )}
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums">
                        {nowVsIpo == null ? (
                          <span className="text-slate-600" title="Needs a live price to compute.">—</span>
                        ) : (
                          <span className={nowVsIpo >= 0 ? "text-bull" : "text-bear"}>{fmtPct(nowVsIpo)}</span>
                        )}
                      </td>
                      <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${r.listing_gain >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(r.listing_gain)}</td>
                      <td className="px-3 py-2 text-right text-[11px] text-slate-300">{r.verdict}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="px-3 py-2 text-[10px] text-slate-500 border-t border-white/[0.06] leading-relaxed">
              <span className="text-slate-400">Now vs IPO</span> = current LTP vs IPO price ·{" "}
              <span className="text-slate-400">Listing Gain</span> &amp; <span className="text-slate-400">Verdict</span> = listing-day snapshot ·{" "}
              <span className="text-amber-400/80">⚡</span> = LTP via Angel One (broker feed) ·{" "}
              <span className="text-slate-400">“—”</span> = no NSE quote (not on Angel One / Yahoo — usually a BSE-only or SME listing)
            </div>
          </Panel>
        </div>
        <div className="lg:col-span-4">
          <Panel title="Watchlist" testId="ipo-watchlist">
            <div className="flex flex-wrap gap-2">
              {data.watchlist?.map((w) => (
                <span key={w} className="setup-chip">{w}</span>
              ))}
            </div>
            {data.note && <p className="text-[11px] text-slate-500 leading-relaxed mt-3 border-t border-white/[0.06] pt-3">{data.note}</p>}
          </Panel>
        </div>
      </div>
    </div>
  );
}
