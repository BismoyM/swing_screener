import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum } from "../lib/format";
import { PageHeader } from "./Market";
import { RetiredBanner } from "../components/RetiredBanner"; // ai_assisted: true
import { ChevronDown, ChevronRight, Sparkles, CheckCircle2, AlertCircle, ShieldCheck } from "lucide-react";

const SIGNOFF_TS = 60;
const FILTERS = ["All", "Needs sign-off", "Ready for Conviction V2", "High conviction (TS≥60)"];

const confTone = (c = "") => {
  const u = (c || "").toUpperCase();
  if (u.includes("HIGH")) return "text-bull";
  if (u.includes("LOW")) return "text-bear";
  return "text-warn";
};
const tsTone = (v) => (v >= 70 ? "text-bull" : v >= 50 ? "text-warn" : "text-bear");
const QUAL = {
  DIRECT: "text-bull border-bull/40 bg-bull/10",
  SUPPORTING: "text-warn border-warn/40 bg-warn/10",
  WEAK: "text-bear border-bear/30 bg-bear/5",
  INSUFFICIENT: "text-slate-500 border-white/[0.08]",
};
const qualCls = (q = "") => QUAL[(q || "").toUpperCase()] || "text-slate-500 border-white/[0.08]";

const DECISION = {
  approved: { label: "approved", dot: "🟢", cls: "text-bull border-bull/40 bg-bull/10" },
  rejected: { label: "rejected", dot: "🔴", cls: "text-bear border-bear/40 bg-bear/10" },
  pending: { label: "pending", dot: "🟡", cls: "text-warn border-warn/40 bg-warn/10" },
};

function applyFilter(profiles, mode) {
  if (mode === "Needs sign-off") return profiles.filter((p) => p.needs_human_review);
  if (mode === "Ready for Conviction V2") return profiles.filter((p) => p.ready);
  if (mode === "High conviction (TS≥60)") return profiles.filter((p) => (p.ts_score || 0) >= SIGNOFF_TS);
  return profiles;
}

export default function ResearchAgent() {
  const [open, setOpen] = useState(null);
  const [filter, setFilter] = useState("All");
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["research-agent"], queryFn: endpoints.researchAgentProfiles });

  const signoff = useMutation({
    mutationFn: (body) => endpoints.researchSignoff(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["research-agent"] }),
  });

  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  const s = data.summary || {};
  const profiles = data.profiles || [];
  const view = applyFilter(profiles, filter);

  return (
    <div className="p-4 min-h-full" data-testid="research-agent-page">
      <PageHeader title="Research Agent" subtitle="Autonomous thesis-scoring + human sign-off queue" />
      <RetiredBanner>Retired: research-agent sign-off pipeline is archived. History only.</RetiredBanner>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-px bg-white/[0.06] border border-white/[0.08] mb-4">
        <Metric label="Candidates" value={s.total} tone="default" />
        <Metric label="Ready for review" value={s.ready} tone="bull" />
        <Metric label="Need sign-off" value={s.needs_review} tone="warn" />
        <Metric label="Signed off" value={s.signed_off} tone="cyan" />
        <Metric label="Avg thesis score" value={fmtNum(s.avg_ts_score, 1)} tone="violet" />
      </div>

      <div className="flex items-center gap-2 mb-3">
        <span className="text-[10px] tracking-[0.14em] uppercase text-slate-500">Show</span>
        <div className="flex flex-wrap gap-1">
          {FILTERS.map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-2.5 py-1 text-[11px] rounded border transition-colors ${
                filter === f
                  ? "border-white/30 bg-white/10 text-white"
                  : "border-white/[0.08] text-slate-400 hover:text-white hover:border-white/20"
              }`}
            >
              {f}
            </button>
          ))}
        </div>
        <span className="ml-auto text-[11px] text-slate-500 font-mono">{view.length}/{profiles.length}</span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {view.map((p) => {
          const dec = DECISION[p.decision] || DECISION.pending;
          const cov = p.coverage || {};
          const covKeys = Object.keys(cov);
          const hi = (p.ts_score || 0) >= SIGNOFF_TS;
          return (
            <div key={p.symbol} className="terminal-panel" data-testid={`ra-profile-${p.symbol}`}>
              <div onClick={() => setOpen(open === p.symbol ? null : p.symbol)} className="flex items-center gap-3 px-4 py-3 cursor-pointer hover:bg-[var(--bg-elevated)]">
                <div className="text-slate-500">{open === p.symbol ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[14px] text-white font-semibold">{p.symbol}</span>
                    {p.ai_used && <Sparkles size={12} className="accent-violet" />}
                    {p.ready ? <CheckCircle2 size={13} className="text-bull" /> : <AlertCircle size={13} className="text-warn" />}
                    <span className={`text-[9px] px-1.5 py-0.5 rounded border ${dec.cls}`}>{dec.dot} {dec.label}</span>
                  </div>
                  <div className="text-[10px] text-slate-500 truncate">{p.company}</div>
                </div>
                <div className="text-right shrink-0">
                  <div className={`font-mono text-[16px] font-semibold ${tsTone(p.ts_score)}`}>{p.ts_validated_yes ?? 0}<span className="text-[10px] text-slate-600">/{p.ts_total || 5}</span></div>
                  <div className="text-[9px] tracking-[0.12em] uppercase text-slate-500">validated YES · {p.unknown_count} unk</div>
                  <div className="text-[9px] text-slate-600 font-mono mt-0.5">V2: {p.ts_score}/100</div>
                </div>
              </div>
              <div className="px-4 pb-2">
                <div className="h-1.5 bg-white/[0.05] rounded-full overflow-hidden">
                  <div className={`h-full ${p.ts_score >= 70 ? "bg-[var(--sem-green)]" : p.ts_score >= 50 ? "bg-[var(--sem-amber)]" : "bg-[var(--sem-red)]"}`} style={{ width: `${Math.min(100, p.ts_score)}%` }} />
                </div>
              </div>
              {open === p.symbol && (
                <div className="border-t border-white/[0.06]">
                  {hi && (
                    <div className="px-4 py-2 flex items-start gap-2 bg-warn/[0.06] border-b border-white/[0.04]">
                      <ShieldCheck size={13} className="text-warn mt-0.5 shrink-0" />
                      <span className="text-[11px] text-warn leading-relaxed">High-conviction (TS ≥ {SIGNOFF_TS}): human sign-off required before Conviction V2 consumes this.</span>
                    </div>
                  )}
                  {!hi && p.needs_human_review && (
                    <div className="px-4 py-2 text-[11px] text-slate-400 bg-white/[0.02] border-b border-white/[0.04]">Flagged for human review (thin evidence or no core data).</div>
                  )}
                  <div className="divide-y divide-white/[0.04]">
                    {p.answers?.map((a, i) => (
                      <div key={i} className="px-4 py-3">
                        <div className="flex items-start justify-between gap-3 mb-1">
                          <div className="text-[12px] text-slate-300 font-medium">{a.question}</div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            {a.evidence_quality && (
                              <span className={`text-[8px] tracking-[0.1em] uppercase px-1 py-0.5 rounded border font-mono ${qualCls(a.evidence_quality)}`}>{a.evidence_quality}</span>
                            )}
                            <span className={`text-[9px] tracking-[0.1em] uppercase font-medium ${confTone(a.confidence)}`}>{a.confidence}</span>
                          </div>
                        </div>
                        <div className="text-[12px] text-white leading-relaxed">{a.answer}</div>
                        {a.evidence && <div className="text-[11px] text-slate-500 leading-relaxed mt-1">{a.evidence}</div>}
                        {a.source && <div className="text-[10px] text-slate-600 mt-1 font-mono">↳ {a.source}{a.publication_date ? ` · ${a.publication_date}` : ""}</div>}
                        {a.reasoning && <div className="text-[10px] text-slate-500 italic leading-relaxed mt-1">why: {a.reasoning}</div>}
                      </div>
                    ))}
                  </div>
                  {covKeys.length > 0 && (
                    <div className="px-4 py-2 border-t border-white/[0.04] flex flex-wrap items-center gap-1.5">
                      <span className="text-[9px] tracking-[0.14em] uppercase text-slate-500 mr-1">coverage</span>
                      {covKeys.map((k) => (
                        <span key={k} className={`text-[10px] px-1.5 py-0.5 rounded border font-mono ${cov[k] ? "text-bull border-bull/30 bg-bull/5" : "text-slate-600 border-white/[0.06]"}`}>
                          {cov[k] ? "✓" : "✗"} {k}
                        </span>
                      ))}
                    </div>
                  )}
                  {(() => {
                    const used = [...new Set((p.answers || []).filter((a) => (a.answer || "").toUpperCase() === "YES").map((a) => a.source).filter(Boolean))];
                    return (
                      <div className="px-4 py-1.5 border-t border-white/[0.04] text-[9px] text-slate-500 leading-relaxed">
                        <span className="tracking-[0.14em] uppercase mr-1">cited by a validated YES:</span>
                        {used.length ? used.slice(0, 4).join("; ") : "none — all checks UNKNOWN/NO (research-only)"}
                      </div>
                    );
                  })()}
                  <SignoffControl profile={p} onSave={(body) => signoff.mutate(body)} saving={signoff.isPending} />
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="text-[11px] text-slate-500 mt-4">Thesis scores are machine-generated research aids, not investment advice. Sign-off decisions are recorded to <span className="font-mono">data/research_signoff.json</span> and shared with the Streamlit dashboard. Verify every claim against primary filings.</p>
    </div>
  );
}

function SignoffControl({ profile, onSave, saving }) {
  const [choice, setChoice] = useState(profile.decision || "pending");
  const [note, setNote] = useState(profile.signoff_note || "");
  const dirty = choice !== (profile.decision || "pending") || note !== (profile.signoff_note || "");
  return (
    <div className="px-4 py-3 border-t border-white/[0.06] bg-white/[0.015]">
      <div className="text-[9px] tracking-[0.14em] uppercase text-slate-500 mb-2">Human sign-off</div>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        {["pending", "approved", "rejected"].map((d) => {
          const t = DECISION[d];
          return (
            <button
              key={d}
              onClick={() => setChoice(d)}
              className={`px-2.5 py-1 text-[11px] rounded border transition-colors ${
                choice === d ? t.cls : "border-white/[0.08] text-slate-400 hover:text-white hover:border-white/20"
              }`}
            >
              {t.dot} {t.label}
            </button>
          );
        })}
      </div>
      <div className="flex items-center gap-2">
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Reviewer note (optional)"
          className="flex-1 bg-black/30 border border-white/[0.08] rounded px-2 py-1 text-[11px] text-white placeholder:text-slate-600 focus:outline-none focus:border-white/25"
        />
        <button
          onClick={() => onSave({ symbol: profile.symbol, decision: choice, note })}
          disabled={saving || !dirty}
          className="px-3 py-1 text-[11px] rounded border border-cyan-400/40 text-cyan-300 hover:bg-cyan-400/10 disabled:opacity-40 disabled:cursor-not-allowed transition-colors shrink-0"
        >
          {saving ? "Saving…" : "Save sign-off"}
        </button>
      </div>
    </div>
  );
}

const Metric = ({ label, value, tone }) => {
  const toneCls = { default: "text-white", bull: "text-bull", warn: "text-warn", cyan: "accent-cyan", violet: "accent-violet" }[tone];
  return (
    <div className="bg-[var(--bg-card)] p-4">
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>{value ?? "—"}</div>
    </div>
  );
};
