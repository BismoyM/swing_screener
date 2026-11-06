import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../lib/api";
import { PageHeader } from "./Market";
import { AlertTriangle, RefreshCw } from "lucide-react";
import RadarTable from "./radar/RadarTable";
import DeepDive from "./radar/DeepDive";
import Themes from "./radar/Themes";
import CaseStudies from "./radar/CaseStudies";
import LiveValidation from "./radar/LiveValidation";

const TABS = ["Radar Table", "Company Deep Dive", "Themes", "Case Studies", "Live Validation"];

function SummaryStat({ value, label, tone = "text-white" }) {
  return (
    <div>
      <span className={`text-[20px] font-extrabold ${tone}`}>{value}</span>
      <span className="text-[10px] tracking-[0.1em] text-slate-500 ml-1">{label}</span>
    </div>
  );
}

export default function Radar() {
  const navigate = useNavigate();
  const [tab, setTab] = useState(0);
  // ai_assisted: true — Themes (2) and Case Studies (3) live behind a "More" toggle.
  const [moreOpen, setMoreOpen] = useState(false);
  const { data, isLoading, isFetching, refetch, dataUpdatedAt } = useQuery({
    queryKey: ["radar"],
    queryFn: endpoints.radar,
    refetchInterval: 30000,
    refetchIntervalInBackground: false,
  });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.summary || {};
  const candidates = data.candidates || [];
  const meta = data.run_metadata || {};
  const cohortLabel = data.cohort_label || "CURRENT RUN";
  const stale = !!data.stale;
  const updatedLabel = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "—";

  const headerAction = (
    <div className="flex items-center gap-3">
      {stale && (
        <span
          className="flex items-center gap-1.5 px-2 h-7 rounded-sm text-[10px] tracking-[0.14em] uppercase border border-[rgba(245,158,11,0.30)] bg-[rgba(245,158,11,0.08)] text-warn"
          title={`Mirrored radar run is ${data.as_of || "an unknown time"} — older than 6h. This page is a read-only mirror of the swing_screener radar; a fresh scan is produced upstream by the dashboard's 'Refresh Scan', not by the terminal.`}
          data-testid="radar-stale"
        >
          <span className="freshness-dot amber" /> Stale
        </span>
      )}
      <span className="text-[10px] tracking-[0.14em] uppercase text-slate-500" data-testid="radar-updated">Checked {updatedLabel}</span>
      <button
        onClick={() => refetch()}
        disabled={isFetching}
        title="Re-read the latest radar cache (read-only mirror). Fresh scans are produced upstream by the swing_screener dashboard, not the terminal."
        className="flex items-center gap-1.5 px-2.5 h-8 border border-white/[0.08] rounded-sm text-[11px] text-slate-300 hover:bg-[var(--bg-elevated)] transition-colors disabled:opacity-60 disabled:cursor-wait"
        data-testid="radar-refresh"
      >
        <RefreshCw size={12} className={isFetching ? "animate-spin" : ""} /> Refresh
      </button>
    </div>
  );

  return (
    <div className="p-4 min-h-full" data-testid="radar-page">
      <PageHeader
        title="🔥 Next Multibagger Watchlist"
        subtitle={`Research candidates ranked by transformation strength — not guaranteed multibaggers · ${data.as_of || ""}`}
        action={headerAction}
      />

      <div className="flex items-start gap-2 text-[11px] text-warn bg-[rgba(245,158,11,0.06)] border border-[rgba(245,158,11,0.2)] rounded-sm px-3 py-2 mb-4">
        <AlertTriangle size={13} className="mt-0.5 shrink-0" />
        <span>Read-only research watchlist. Not a buy list.</span>
      </div>

      {/* Current-run badge — canonical run identity shared with the dashboard */}
      <div className="flex gap-2.5 flex-wrap items-center mb-2 text-[10px] tracking-[0.04em]" data-testid="radar-run-badge">
        <span className="px-2 py-0.5 rounded-sm font-extrabold text-[#5BB4FF] bg-[rgba(33,150,243,0.14)] border border-[rgba(33,150,243,0.3)]">
          ● {cohortLabel}
        </span>
        {meta.run_id && <span className="text-slate-600">run <b className="text-slate-300">{meta.run_id}</b></span>}
        {meta.evaluation_date && <span className="text-slate-600">eval <b className="text-slate-300">{meta.evaluation_date}</b></span>}
        {meta.status && <span className="text-slate-600">status <b className="text-slate-300">{meta.status}</b></span>}
        {meta.conviction_version && (
          <span className="text-slate-600">
            conviction <b className="text-slate-300">{meta.conviction_version}</b> · selection <b className="text-slate-300">{meta.selection_version}</b>
          </span>
        )}
      </div>

      {/* Summary bar */}
      <div className="flex gap-6 flex-wrap items-center bg-white/[0.025] border border-white/[0.06] rounded-md px-4 py-2.5 mb-4">
        <SummaryStat value={s.scanned ?? candidates.length} label="SCANNED" />
        <SummaryStat value={s.strong_signals ?? 0} label="STRONG SIGNALS" tone="text-bull" />
        <SummaryStat value={s.undiscovered ?? 0} label="UNDISCOVERED" tone="text-[#2196F3]" />
        <SummaryStat value={`${s.avg_data ?? 0}%`} label="AVG DATA" />
        <div className="flex-1" />
        <div className="text-[10px] text-slate-600">Updated: {s.updated || "—"}</div>
      </div>

      {/* Sub-tab nav */}
      <div className="flex gap-1 border-b border-white/[0.08] mb-4 overflow-x-auto">
        {TABS.map((t, i) => ((i === 2 || i === 3) && !(moreOpen || tab === 2 || tab === 3)) ? null : (
          <button
            key={t}
            onClick={() => setTab(i)}
            className={`px-3 py-2 text-[12px] font-medium whitespace-nowrap border-b-2 -mb-px transition-colors ${
              tab === i ? "border-bull text-white" : "border-transparent text-slate-500 hover:text-slate-300"
            }`}
            data-testid={`radar-subtab-${i}`}
          >
            {t}
          </button>
        ))}
        <button
          onClick={() => setMoreOpen((v) => !v)}
          className="px-3 py-2 text-[11px] whitespace-nowrap border-b-2 -mb-px border-transparent text-slate-600 hover:text-slate-300"
          data-testid="radar-more-toggle"
        >
          {moreOpen || tab === 2 || tab === 3 ? "Less ◂" : "More ▸"}
        </button>
      </div>

      {tab === 0 && <RadarTable candidates={candidates} navigate={navigate} />}
      {tab === 1 && <DeepDive candidates={candidates} />}
      {tab === 2 && <Themes themes={data.themes || []} />}
      {tab === 3 && <CaseStudies />}
      {tab === 4 && <LiveValidation />}
    </div>
  );
}
