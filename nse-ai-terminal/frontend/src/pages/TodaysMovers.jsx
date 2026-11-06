import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { fmtNum } from "../lib/format";
import { PageHeader } from "./Market";
import { Input } from "../components/ui/input";
import { Search, ArrowUpDown, Flame } from "lucide-react";

// ai_assisted: true — retired Vivek/OUR (Phase-9) columns hidden behind SHOW_RETIRED.
const SHOW_RETIRED = false;

// Assessment is a legacy LABEL from backend engine outputs — never a new
// score; not an entry signal. Tones mirror the rest of the terminal's semantic palette.
const VERDICT_META = {
  INVESTIGATE: { label: "🔥 Investigate", cls: "text-bull border-[var(--sem-green)]/40 bg-[var(--sem-green)]/10" },
  WATCH: { label: "⚠ Watch", cls: "text-warn border-[var(--sem-amber)]/40 bg-[var(--sem-amber)]/10" },
  REJECT: { label: "✗ Reject", cls: "text-slate-400 border-white/10 bg-white/[0.03]" },
  UNKNOWN: { label: "? Unknown", cls: "text-slate-500 border-white/10 bg-white/[0.02]" },
};

const VIVEK_TONE = {
  CONFIRMED_BUY: "text-bull",
  BUY: "text-bull",
  HOLD: "text-slate-300",
  SELL: "text-bear",
  CLOSE: "text-bear",
  EXIT_CONSERVATIVE: "text-warn",
  EXIT_AGGRESSIVE: "text-bear",
};

const SOURCE_LABEL = {
  TOP_GAINER: "Gainer",
  MOST_ACTIVE: "Volume",
  NEAR_52W_HIGH: "52W-High",
  SECTOR_LEADER: "Green-Sector",
};

const VERDICT_OPTS = ["All", "INVESTIGATE", "WATCH", "REJECT", "UNKNOWN"];
const SOURCE_OPTS = ["All", "TOP_GAINER", "MOST_ACTIVE", "NEAR_52W_HIGH", "SECTOR_LEADER"];
const SORT_OPTS = SHOW_RETIRED
  ? ["Verdict ↓", "% Change ↓", "OUR Score ↓", "Vol Surge ↓"]
  : ["Verdict ↓", "% Change ↓", "Vol Surge ↓"];
const SORT_KEY = { "% Change ↓": "pct_change", "OUR Score ↓": "our_score", "Vol Surge ↓": "vol_surge" };
const VERDICT_RANK = { INVESTIGATE: 0, WATCH: 1, REJECT: 2, UNKNOWN: 3 };

export default function TodaysMovers() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["todays-movers"],
    queryFn: () => endpoints.todaysMovers(),
    refetchInterval: 60000,
    refetchIntervalInBackground: false,
  });

  const [verdict, setVerdict] = useState("All");
  const [source, setSource] = useState("All");
  const [sortBy, setSortBy] = useState("Verdict ↓");
  const [q, setQ] = useState("");
  const [colSort, setColSort] = useState(null);

  const all = data?.movers || [];

  const rows = useMemo(() => {
    let r = [...all];
    const t = q.trim().toUpperCase();
    if (verdict !== "All") r = r.filter((m) => m.verdict === verdict);
    if (source !== "All") r = r.filter((m) => (m.sources || []).includes(source));
    if (t) r = r.filter((m) => (m.symbol || "").toUpperCase().includes(t) || (m.company_name || "").toUpperCase().includes(t));

    if (colSort) {
      const dir = colSort.dir === "asc" ? 1 : -1;
      r.sort((a, b) => {
        const av = a[colSort.key], bv = b[colSort.key];
        if (typeof av === "string") return (av || "").localeCompare(bv || "") * dir;
        return ((av ?? -Infinity) - (bv ?? -Infinity)) * dir;
      });
    } else if (sortBy === "Verdict ↓") {
      r.sort(
        (a, b) =>
          (VERDICT_RANK[a.verdict] ?? 9) - (VERDICT_RANK[b.verdict] ?? 9) ||
          (b.our_score ?? -1) - (a.our_score ?? -1),
      );
    } else {
      const k = SORT_KEY[sortBy];
      r.sort((a, b) => (b[k] ?? -Infinity) - (a[k] ?? -Infinity));
    }
    return r;
  }, [all, verdict, source, q, sortBy, colSort]);

  const counts = useMemo(() => {
    const c = { INVESTIGATE: 0, WATCH: 0, REJECT: 0, UNKNOWN: 0 };
    for (const m of all) c[m.verdict] = (c[m.verdict] || 0) + 1;
    return c;
  }, [all]);

  const toggleSort = (key) =>
    setColSort((s) => (s?.key === key ? { key, dir: s.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" }));

  const freshness = data?.freshness;
  const nseTs = Object.values(data?.source_status || {}).find((s) => s?.ok)?.timestamp;

  return (
    <div className="p-4 min-h-full" data-testid="movers-page">
      <PageHeader
        title="Today's Movers"
        subtitle={
          data
            ? `discovery only · ${data.discovered_total ?? 0} discovered · ${data.assessed_total ?? 0} assessed · NSE ${nseTs || "—"}`
            : "Discovering today's strongest movers…"
        }
        action={<FreshnessBadge freshness={freshness} source={data?.data_source} stale={data?.stale} />}
      />

      {/* Discovery is NOT an entry signal — say so plainly, once. */}
      <div className="mb-3 px-3 py-2 terminal-panel text-[11px] text-slate-500 flex items-center gap-2">
        <Flame size={13} className="text-[var(--accent-cyan)]" strokeWidth={1.5} />
        <span>Discovery only, not an entry signal.</span>
      </div>

      {/* Filter bar */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-3">
        <SelectField label="Verdict" value={verdict} onChange={setVerdict} options={VERDICT_OPTS} />
        <SelectField label="Source" value={source} onChange={(v) => setSource(v)} options={SOURCE_OPTS} />
        <SelectField label="Sort" value={sortBy} onChange={(v) => { setSortBy(v); setColSort(null); }} options={SORT_OPTS} />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-600 mb-1">Search</div>
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500" strokeWidth={1.5} />
            <Input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Symbol or name…"
              className="pl-8 h-8 bg-[var(--bg-card)] border-white/[0.08] rounded-sm text-[12px]"
              data-testid="movers-search"
            />
          </div>
        </div>
      </div>

      {/* Verdict tally */}
      <div className="flex items-center gap-3 flex-wrap mb-3 px-3 py-2 terminal-panel text-[11px] font-mono" data-testid="movers-summary">
        <SummaryItem label="SHOWING" value={`${rows.length} / ${all.length}`} />
        <span className="text-slate-700">·</span>
        <SummaryItem label="INVESTIGATE" value={counts.INVESTIGATE} />
        <span className="text-slate-700">·</span>
        <SummaryItem label="WATCH" value={counts.WATCH} />
        <span className="text-slate-700">·</span>
        <SummaryItem label="REJECT" value={counts.REJECT} />
        <span className="text-slate-700">·</span>
        <SummaryItem label="UNKNOWN" value={counts.UNKNOWN} />
        {(data?.errors || []).length > 0 && (
          <>
            <span className="text-slate-700">·</span>
            <span className="text-[var(--warn)]" title={(data.errors || []).join("\n")}>
              {data.errors.length} source issue{data.errors.length > 1 ? "s" : ""}
            </span>
          </>
        )}
      </div>

      {/* Table */}
      <div className="terminal-panel overflow-hidden" data-testid="movers-table">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
              <Th onClick={() => toggleSort("symbol")} active={colSort?.key === "symbol"}>Symbol</Th>
              <Th className="text-left">Source</Th>
              <Th onClick={() => toggleSort("pct_change")} active={colSort?.key === "pct_change"} num>% Chg</Th>
              <Th onClick={() => toggleSort("volume")} active={colSort?.key === "volume"} num>Volume</Th>
              <Th onClick={() => toggleSort("vol_surge")} active={colSort?.key === "vol_surge"} num>Vol Surge</Th>
              <Th onClick={() => toggleSort("dist_from_52w_high_pct")} active={colSort?.key === "dist_from_52w_high_pct"} num>52W High</Th>
              {SHOW_RETIRED && <Th onClick={() => toggleSort("our_score")} active={colSort?.key === "our_score"} num>OUR</Th>}
              {SHOW_RETIRED && <Th onClick={() => toggleSort("vivek_state")} active={colSort?.key === "vivek_state"}>VIVEK</Th>}
              <Th className="text-left">Assessment (legacy)</Th>
            </tr>
          </thead>
          <tbody>
            {isLoading &&
              Array.from({ length: 12 }).map((_, i) => (
                <tr key={i} className="border-b border-white/[0.04]">
                  <td colSpan={SHOW_RETIRED ? 9 : 7} className="h-9 animate-pulse bg-white/[0.02]" />
                </tr>
              ))}
            {!isLoading && rows.length === 0 && (
              <tr>
                <td colSpan={SHOW_RETIRED ? 9 : 7} className="text-center text-slate-500 py-8 text-[12px]">
                  No movers discovered {verdict !== "All" || source !== "All" || q ? "for these filters" : "yet"}.
                </td>
              </tr>
            )}
            {rows.map((m, i) => {
              const vm = VERDICT_META[m.verdict] || VERDICT_META.UNKNOWN;
              return (
                <tr
                  key={m.symbol}
                  onClick={() => navigate(`/stock/${m.symbol}`)}
                  data-testid={`movers-row-${m.symbol}`}
                  title={(m.reasons || []).join(" · ") || m.analysis_note || ""}
                  className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors stagger-in"
                  style={{ animationDelay: `${Math.min(i * 12, 300)}ms` }}
                >
                  <td className="px-3 py-2 text-left">
                    <span className="font-mono text-[13px] text-white font-medium">{m.symbol}</span>
                    <div className="text-[11px] text-slate-500 truncate max-w-[160px]">{m.company_name || m.sector || ""}</div>
                  </td>
                  <td className="px-3 py-2 text-left">
                    <div className="flex flex-wrap gap-1">
                      {(m.sources || []).map((s) => (
                        <span key={s} className="px-1.5 py-0.5 text-[9px] font-mono uppercase tracking-wide rounded-sm border border-white/10 text-slate-400">
                          {SOURCE_LABEL[s] || s}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className={`px-3 py-2 text-right font-mono text-[13px] tabular-nums ${pctTone(m.pct_change)}`}>
                    {m.pct_change != null ? `${m.pct_change > 0 ? "+" : ""}${fmtNum(m.pct_change, 1)}%` : "—"}
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">{fmtVol(m.volume)}</td>
                  <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${(m.vol_surge ?? 0) >= 1.5 ? "accent-cyan" : "text-slate-400"}`}>
                    {m.vol_surge != null ? `${fmtNum(m.vol_surge, 1)}×` : "—"}
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">
                    {m.dist_from_52w_high_pct != null ? `-${fmtNum(m.dist_from_52w_high_pct, 1)}%` : "—"}
                  </td>
                  {SHOW_RETIRED && (
                    <td className="px-3 py-2 text-right">
                      {m.our_score != null ? <ScoreCell score={m.our_score} state={m.our_state} /> : <span className="text-slate-600 font-mono text-[12px]">—</span>}
                    </td>
                  )}
                  {SHOW_RETIRED && (
                    <td className={`px-3 py-2 text-left font-mono text-[11px] ${VIVEK_TONE[m.vivek_state] || "text-slate-500"}`}>
                      {m.vivek_state || "—"}
                    </td>
                  )}
                  <td className="px-3 py-2 text-left">
                    <span className={`px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm border ${vm.cls}`}>
                      {vm.label}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function pctTone(v) {
  if (v == null) return "text-slate-400";
  return v > 0 ? "text-bull" : v < 0 ? "text-bear" : "text-slate-300";
}

function fmtVol(v) {
  if (v == null) return "—";
  if (v >= 1e7) return `${fmtNum(v / 1e7, 2)}Cr`;
  if (v >= 1e5) return `${fmtNum(v / 1e5, 2)}L`;
  if (v >= 1e3) return `${fmtNum(v / 1e3, 1)}K`;
  return fmtNum(v, 0);
}

function FreshnessBadge({ freshness, source, stale }) {
  if (freshness === "fresh" && !stale) {
    return (
      <span className="px-2 h-7 inline-flex items-center gap-1.5 border border-emerald-500/40 text-emerald-400 rounded-sm text-[10px] font-mono uppercase tracking-wider" title={source}>
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
        Live · Fresh
      </span>
    );
  }
  if (freshness === "unknown") {
    return (
      <span className="px-2 h-7 inline-flex items-center border border-white/20 text-slate-400 rounded-sm text-[10px] font-mono uppercase tracking-wider" title={source}>
        Source Unknown
      </span>
    );
  }
  return (
    <span className="px-2 h-7 inline-flex items-center border border-[var(--warn)]/40 text-[var(--warn)] rounded-sm text-[10px] font-mono uppercase tracking-wider" title={source}>
      Stale
    </span>
  );
}

function SelectField({ label, value, onChange, options }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-slate-600 mb-1">{label}</div>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid={`movers-filter-${label}`}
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

const ScoreCell = ({ score, state }) => {
  const tone = score >= 70 ? "text-bull" : score >= 55 ? "text-warn" : "text-slate-400";
  return (
    <div className="inline-flex items-center gap-2 justify-end" title={state || ""}>
      <div className="w-10 h-1 bg-white/[0.06] rounded-full overflow-hidden">
        <div
          className={`h-full ${score >= 70 ? "bg-[var(--sem-green)]" : score >= 55 ? "bg-[var(--sem-amber)]" : "bg-slate-600"}`}
          style={{ width: `${Math.min(100, score)}%` }}
        />
      </div>
      <span className={`font-mono text-[13px] tabular-nums font-medium ${tone}`}>{score}</span>
    </div>
  );
};
