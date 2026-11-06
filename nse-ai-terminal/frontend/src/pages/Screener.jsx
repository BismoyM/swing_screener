import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum } from "../lib/format";
import { PageHeader } from "./Market";
import { Input } from "../components/ui/input";
import { Search, ArrowUpDown } from "lucide-react";
import { LivePrice } from "../components/LivePrice";

const riskTone = {
  Low: "text-bull",
  Medium: "text-warn",
  High: "text-bear",
};

// mirrors dashboard.py screener filter bar (exact thresholds / maps)
const VOL_THRESH = { Any: 0, ">1.3×": 1.3, ">2.0×": 2.0, ">3.0×": 3.0 };
const VOL_OPTS = ["Any", ">1.3×", ">2.0×", ">3.0×"];
const IPO_OPTS = ["All", ">90d (established)", "30–90d", "<30d (new)"];
const RISK_OPTS = ["All", "Low", "Medium", "High"];
const SORT_OPTS = ["Score ↓", "R:R ↓", "Confidence ↓"];
const PATTERN_OPTS = [
  "All",
  "🔺 Ascending Triangle",
  "📈 Stoch Crossover",
  "🔨 Hammer",
  "🌅 Morning Star",
  "🪖 Three White Soldiers",
  "🕯 Bullish Engulfing",
];
const PATTERN_MAP = { "🔺 Ascending Triangle": "Ascending Triangle", "📈 Stoch Crossover": "Stoch Crossover" };
const CANDLE_MAP = {
  "🔨 Hammer": "hammer",
  "🌅 Morning Star": "morning_star",
  "🪖 Three White Soldiers": "three_white_soldiers",
  "🕯 Bullish Engulfing": "bullish_engulfing",
};
const SORT_KEY = { "Score ↓": "score", "R:R ↓": "rr", "Confidence ↓": "confidence" };

export default function Screener() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["screener"],
    queryFn: () => endpoints.screener({}),
    refetchInterval: 15000,
    refetchIntervalInBackground: false,
  });

  const [minScore, setMinScore] = useState(50);
  const [setup, setSetup] = useState("All");
  const [sector, setSector] = useState("All");
  const [risk, setRisk] = useState("All");
  const [sortBy, setSortBy] = useState("Score ↓");
  const [q, setQ] = useState("");
  const [minConf, setMinConf] = useState(0);
  const [minVol, setMinVol] = useState("Any");
  const [ipoAge, setIpoAge] = useState("All");
  const [pattern, setPattern] = useState("All");
  // ai_assisted: true — secondary filters collapsed; auto-open when any is non-default
  const moreActive = minConf > 0 || minVol !== "Any" || ipoAge !== "All" || pattern !== "All";
  const [moreOpen, setMoreOpen] = useState(moreActive);
  const showMore = moreOpen || moreActive;
  const [colSort, setColSort] = useState(null); // column-header override {key, dir}

  const setupTypes = data?.setup_types || [];
  const allSectors = data?.all_sectors || [];
  const total = (data?.results || []).length;

  const rows = useMemo(() => {
    let r = data?.results || [];
    const t = q.trim().toUpperCase();
    r = r.filter(
      (o) =>
        (o.score || 0) >= minScore &&
        (setup === "All" || o.setup_type === setup) &&
        (!t || (o.symbol || "").toUpperCase().includes(t) || (o.name || "").toUpperCase().includes(t)),
    );
    if (sector !== "All") r = r.filter((o) => o.sector === sector);
    if (risk !== "All") r = r.filter((o) => o.risk === risk);
    if (minConf > 0) r = r.filter((o) => (o.confidence || 0) >= minConf);
    if (VOL_THRESH[minVol] > 0) r = r.filter((o) => (o.vol_ratio || 0) >= VOL_THRESH[minVol]);
    if (ipoAge === ">90d (established)") r = r.filter((o) => (o.ipo_age_days || 0) >= 90);
    else if (ipoAge === "30–90d") r = r.filter((o) => (o.ipo_age_days || 0) >= 30 && (o.ipo_age_days || 0) < 90);
    else if (ipoAge === "<30d (new)") r = r.filter((o) => (o.ipo_age_days || 0) < 30);
    if (pattern !== "All") {
      if (CANDLE_MAP[pattern]) r = r.filter((o) => (o.candlestick_patterns || []).includes(CANDLE_MAP[pattern]));
      else r = r.filter((o) => (o.patterns || []).includes(PATTERN_MAP[pattern] || ""));
    }
    const key = colSort?.key || SORT_KEY[sortBy] || "score";
    const dir = colSort ? (colSort.dir === "asc" ? 1 : -1) : -1;
    r = [...r].sort((a, b) => {
      const av = a[key],
        bv = b[key];
      if (typeof av === "string") return (av || "").localeCompare(bv || "") * dir;
      return ((av || 0) - (bv || 0)) * dir;
    });
    return r;
  }, [data, minScore, setup, sector, risk, minConf, minVol, ipoAge, pattern, q, sortBy, colSort]);

  const summary = useMemo(() => {
    const n = rows.length;
    if (!n) return null;
    return {
      n,
      avgScore: rows.reduce((s, r) => s + (r.score || 0), 0) / n,
      avgRr: rows.reduce((s, r) => s + (r.rr || 0), 0) / n,
      avgConf: rows.reduce((s, r) => s + (r.confidence || 0), 0) / n,
    };
  }, [rows]);

  const toggleSort = (key) =>
    setColSort((s) => (s?.key === key ? { key, dir: s.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" }));

  return (
    <div className="p-4 min-h-full" data-testid="screener-page">
      <PageHeader
        title="Screener"
        subtitle={
          data
            ? `${data.universe_size} scanned · min score ${data.min_score} · top ${data.top_score} · ${
                data.scan_time ? new Date(data.scan_time).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "—"
              }`
            : "Scanning universe…"
        }
        action={
          data?.source === "demo" ? (
            <span className="px-2 h-7 inline-flex items-center border border-[var(--warn)]/40 text-[var(--warn)] rounded-sm text-[10px] font-mono uppercase tracking-wider">
              Demo Data
            </span>
          ) : data?.prices_live ? (
            <span
              className="px-2 h-7 inline-flex items-center gap-1.5 border border-emerald-500/40 text-emerald-400 rounded-sm text-[10px] font-mono uppercase tracking-wider"
              title={`Live LTP overlay · source ${data.prices_source || "market"}`}
            >
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              Live{" "}
              {data.prices_as_of
                ? new Date(data.prices_as_of).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })
                : ""}
            </span>
          ) : null
        }
      />

      {/* Filter bar — row 1 */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 mb-2">
        <SliderField label="Min Score" min={40} max={100} value={minScore} onChange={setMinScore} />
        <SelectField label="Setup" value={setup} onChange={setSetup} options={["All", ...setupTypes]} />
        <SelectField label="Sector" value={sector} onChange={setSector} options={["All", ...allSectors]} />
        <SelectField label="Risk" value={risk} onChange={setRisk} options={RISK_OPTS} />
        <SelectField label="Sort" value={sortBy} onChange={(v) => { setSortBy(v); setColSort(null); }} options={SORT_OPTS} />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-600 mb-1">Search</div>
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500" strokeWidth={1.5} />
            <Input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="RELIANCE or Amara Raja…"
              className="pl-8 h-8 bg-[var(--bg-card)] border-white/[0.08] rounded-sm text-[12px]"
              data-testid="screener-search"
            />
          </div>
        </div>
      </div>

      <div className="text-[11px] text-slate-500 mb-2" data-testid="screener-research-note">Research view · swing paper entries retired</div>

      {/* Filter bar — row 2 (collapsed) */}
      <button
        type="button"
        onClick={() => setMoreOpen((o) => !o)}
        className="text-[11px] text-slate-400 hover:text-slate-200 mb-2"
        data-testid="screener-more-filters"
      >
        {showMore ? "More filters ▾" : "More filters ▸"}
      </button>
      {showMore && <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-3">
        <SliderField label="Min Confidence" min={0} max={90} step={5} value={minConf} onChange={setMinConf} suffix="%" />
        <SelectField label="Min Volume" value={minVol} onChange={setMinVol} options={VOL_OPTS} />
        <SelectField label="IPO Age" value={ipoAge} onChange={setIpoAge} options={IPO_OPTS} />
        <SelectField label="Pattern" value={pattern} onChange={setPattern} options={PATTERN_OPTS} />
      </div>}

      {/* Summary bar (reactive — mirrors dashboard.py screener-stats-bar) */}
      <div
        className="flex items-center gap-3 flex-wrap mb-3 px-3 py-2 terminal-panel text-[11px] font-mono"
        data-testid="screener-summary"
      >
        {summary ? (
          <>
            <SummaryItem label="SHOWING" value={`${summary.n} / ${total}`} />
          </>
        ) : (
          <span className="text-slate-500 mx-auto">⚠️ No stocks match your filters — try relaxing the criteria</span>
        )}
      </div>

      {/* Table */}
      <div className="terminal-panel overflow-hidden" data-testid="screener-table">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <Th onClick={() => toggleSort("symbol")} active={colSort?.key === "symbol"}>Symbol</Th>
              <Th className="text-left">Sector</Th>
              <Th onClick={() => toggleSort("price")} active={colSort?.key === "price"} num>Price</Th>
              <Th onClick={() => toggleSort("score")} active={colSort?.key === "score"} num>Score</Th>
              <Th onClick={() => toggleSort("confidence")} active={colSort?.key === "confidence"} num>Conf</Th>
              <Th onClick={() => toggleSort("rr")} active={colSort?.key === "rr"} num>R:R</Th>
              <Th onClick={() => toggleSort("risk")} active={colSort?.key === "risk"} num>Risk</Th>
              <Th className="text-left">Setup</Th>
              <Th onClick={() => toggleSort("vol_ratio")} active={colSort?.key === "vol_ratio"} num>Vol×</Th>
              <Th onClick={() => toggleSort("adx")} active={colSort?.key === "adx"} num>ADX</Th>
              <Th onClick={() => toggleSort("rsi")} active={colSort?.key === "rsi"} num>RSI</Th>
            </tr>
          </thead>
          <tbody>
            {isLoading &&
              Array.from({ length: 12 }).map((_, i) => (
                <tr key={i} className="border-b border-white/[0.04]">
                  <td colSpan={11} className="h-9 animate-pulse bg-white/[0.02]" />
                </tr>
              ))}
            {rows.map((r, i) => (
              <tr
                key={r.symbol}
                onClick={() => navigate(`/stock/${r.symbol}`)}
                data-testid={`screener-row-${r.symbol}`}
                className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors stagger-in"
                style={{ animationDelay: `${Math.min(i * 12, 300)}ms` }}
              >
                <td className="px-3 py-2 text-left">
                  <span className="font-mono text-[13px] text-white font-medium">{r.symbol}</span>
                  <div className="text-[11px] text-slate-500 truncate max-w-[160px]">{r.name}</div>
                </td>
                <td className="px-3 py-2 text-left text-[12px] text-slate-400">{r.sector}</td>
                <td className="px-3 py-2 text-right text-slate-200 text-[13px]"><LivePrice symbol={r.symbol} /></td>
                <td className="px-3 py-2 text-right">
                  <ScoreCell score={r.score} />
                </td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(r.confidence, 0)}%</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] accent-cyan tabular-nums">{fmtNum(r.rr, 1)}×</td>
                <td className={`px-3 py-2 text-right font-mono text-[11px] tabular-nums ${riskTone[r.risk] || "text-slate-400"}`}>{r.risk}</td>
                <td className="px-3 py-2 text-left text-[11px] text-slate-400 font-mono">{r.setup}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] accent-cyan tabular-nums">{r.vol_ratio != null ? `${fmtNum(r.vol_ratio, 1)}×` : "—"}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(r.adx, 1)}</td>
                <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtNum(r.rsi, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SelectField({ label, value, onChange, options }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-slate-600 mb-1">{label}</div>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid={`filter-${label}`}
        className="w-full h-8 bg-[var(--bg-card)] border border-white/[0.08] rounded-sm text-[12px] text-slate-200 px-2 focus:outline-none focus:border-[var(--accent-cyan)]/40 cursor-pointer"
      >
        {options.map((o) => (
          <option key={o} value={o} className="bg-[var(--bg-card)] text-slate-200">
            {o}
          </option>
        ))}
      </select>
    </div>
  );
}

function SliderField({ label, min, max, step = 1, value, onChange, suffix = "" }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <span className="text-[10px] uppercase tracking-wider text-slate-600">{label}</span>
        <span className="text-[11px] font-mono text-[var(--accent-cyan)] tabular-nums">
          {value}
          {suffix}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        data-testid={`filter-${label}`}
        className="w-full h-8 accent-[var(--accent-cyan)] cursor-pointer"
      />
    </div>
  );
}

const SummaryItem = ({ label, value }) => (
  <span className="inline-flex items-center gap-1.5">
    <span className="text-slate-500 tracking-wider">{label}</span>
    <span className="text-slate-100 font-medium">{value}</span>
  </span>
);

const Th = ({ children, onClick, active, num, className = "" }) => (
  <th
    onClick={onClick}
    className={`px-3 py-2 font-medium ${num ? "text-right" : "text-left"} ${onClick ? "cursor-pointer hover:text-slate-300" : ""} ${
      active ? "text-[var(--accent-cyan)]" : ""
    } ${className}`}
  >
    <span className={`inline-flex items-center gap-1 ${num ? "flex-row-reverse" : ""}`}>
      {children}
      {onClick && <ArrowUpDown size={10} className="opacity-50" />}
    </span>
  </th>
);

const ScoreCell = ({ score }) => {
  const tone = score >= 68 ? "text-bull" : score >= 52 ? "text-warn" : "text-slate-400";
  return (
    <div className="inline-flex items-center gap-2 justify-end">
      <div className="w-10 h-1 bg-white/[0.06] rounded-full overflow-hidden">
        <div
          className={`h-full ${score >= 68 ? "bg-[var(--sem-green)]" : score >= 52 ? "bg-[var(--sem-amber)]" : "bg-slate-600"}`}
          style={{ width: `${score}%` }}
        />
      </div>
      <span className={`font-mono text-[13px] tabular-nums font-medium ${tone}`}>{score}</span>
    </div>
  );
};
