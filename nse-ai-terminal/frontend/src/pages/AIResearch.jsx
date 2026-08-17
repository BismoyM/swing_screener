import { useEffect, useRef, useState } from "react";
import { useSearchParams, Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { Panel } from "../components/Panel";
import { Input } from "../components/ui/input";
import { toast } from "sonner";
import { Sparkles, Check, HelpCircle, X, ShieldAlert, Play, Loader2, BadgeCheck, FileText } from "lucide-react";

const verdictIcon = { YES: Check, UNKNOWN: HelpCircle, NO: X };
const verdictTone = { YES: "text-bull", UNKNOWN: "text-warn", NO: "text-bear" };
const conclusionTone = { STRONG: "decision-go", MODERATE: "decision-cautious", WEAK: "decision-nogo" };
const confTone = { high: "text-bull", medium: "text-warn", low: "text-slate-500" };
const DEFAULT_SYMBOL = "THYROCARE";
const FALLBACK_SYMBOLS = ["THYROCARE", "BHARTIARTL", "NAVINFLUOR", "PRECWIRE", "MINDACORP", "BAJAJ-AUTO", "GLAND", "MANALIPETC", "GPPL", "CHENNPETRO"];

export default function AIResearch() {
  const [params] = useSearchParams();
  const [symbol, setSymbol] = useState((params.get("symbol") || DEFAULT_SYMBOL).toUpperCase());
  const [activeStage, setActiveStage] = useState(-1);
  const timers = useRef([]);

  const mutation = useMutation({
    mutationFn: (s) => endpoints.aiResearch(s),
    onSuccess: (data) => {
      if (data.available === false) {
        setActiveStage(-1);
        toast.info(`No research profile for ${data.symbol}`);
        return;
      }
      runPipeline(data.stages?.length || 5);
      toast.success(`Research complete · ${data.name} (${data.conclusion})`);
    },
    onError: () => toast.error("Research failed. Try another symbol."),
  });

  const data = mutation.data;
  const researched = data?.researched_symbols || FALLBACK_SYMBOLS;

  const runPipeline = (n) => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
    setActiveStage(0);
    for (let i = 1; i <= n; i++) {
      timers.current.push(setTimeout(() => setActiveStage(i), i * 420));
    }
  };

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const run = (sym) => {
    const s = (sym ?? symbol).trim().toUpperCase();
    if (!s) return;
    setSymbol(s);
    setActiveStage(-1);
    mutation.mutate(s);
  };

  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stages = data?.stages || ["Planning", "Gathering evidence", "Assessing", "Synthesizing", "Finalizing"];
  const pipelineDone = activeStage >= stages.length;
  const notFound = data && data.available === false;
  const showResults = data && data.available !== false && pipelineDone;

  return (
    <div className="p-4 min-h-full relative" data-testid="ai-research-page" style={{ background: "var(--bg-ai)" }}>
      <div
        className="absolute pointer-events-none"
        style={{ inset: 0, background: "radial-gradient(700px 240px at 20% 0%, rgba(124,107,255,0.10), transparent 70%)" }}
      />
      {/* Header */}
      <div className="flex items-center justify-between mb-4 stagger-in relative">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 flex items-center justify-center bg-[var(--accent-violet)]/10 border border-[var(--accent-violet)]/30 rounded-sm">
            <Sparkles size={16} className="accent-violet" strokeWidth={1.6} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-medium tracking-tight text-white">AI Research Agent</h1>
              <span className="ai-badge">LangGraph · Transformation Thesis</span>
            </div>
            <p className="text-[13px] text-slate-500 mt-0.5">Decision-support only — a human must sign off before capital is committed.</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Input
            value={symbol}
            onChange={(e) => setSymbol(e.target.value.toUpperCase())}
            onKeyDown={(e) => e.key === "Enter" && run()}
            placeholder="Symbol"
            className="w-36 h-9 font-mono bg-[var(--bg-card)] border-white/[0.08] rounded-sm uppercase"
            data-testid="research-symbol-input"
          />
          <button
            onClick={() => run()}
            disabled={mutation.isPending}
            data-testid="run-research"
            className="flex items-center gap-2 px-4 h-9 bg-[var(--accent-violet)]/[0.12] border border-[var(--accent-violet)]/40 text-[var(--accent-violet)] hover:bg-[var(--accent-violet)]/[0.2] rounded-sm text-[13px] font-medium transition-colors disabled:opacity-50"
          >
            {mutation.isPending ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
            Run Research
          </button>
        </div>
      </div>

      {/* Researched-symbol picker — only these have real transformation profiles */}
      <div className="flex items-center gap-2 flex-wrap mb-4 relative" data-testid="researched-picker">
        <span className="text-[10px] tracking-[0.16em] uppercase text-slate-600 mr-1">Researched</span>
        {researched.map((s) => (
          <button
            key={s}
            onClick={() => run(s)}
            className={`px-2.5 h-7 rounded-sm border font-mono text-[11px] transition-colors ${
              symbol === s
                ? "border-[var(--accent-violet)]/50 bg-[var(--accent-violet)]/[0.12] text-[var(--accent-violet)]"
                : "border-white/[0.08] text-slate-400 hover:text-slate-200 hover:border-white/[0.16]"
            }`}
            data-testid={`chip-${s}`}
          >
            {s}
          </button>
        ))}
      </div>

      {/* Pipeline */}
      {!notFound && (
      <div className="terminal-panel mb-4 relative" data-testid="pipeline">
        <div className="flex items-center gap-0 px-4 py-4 overflow-x-auto">
          {stages.map((stage, i) => {
            const done = activeStage > i;
            const active = activeStage === i;
            return (
              <div key={stage} className="flex items-center shrink-0">
                <div className="flex flex-col items-center gap-2" data-testid={`stage-${i}`}>
                  <div
                    className={`w-9 h-9 rounded-full flex items-center justify-center border transition-all duration-300 ${
                      done
                        ? "border-[var(--accent-violet)] bg-[var(--accent-violet)]/20 text-[var(--accent-violet)]"
                        : active
                        ? "border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10 text-[var(--accent-cyan)] signal-pulse"
                        : "border-white/[0.1] text-slate-600"
                    }`}
                  >
                    {done ? <Check size={16} strokeWidth={2} /> : active ? <Loader2 size={15} className="animate-spin" /> : <span className="font-mono text-xs">{i + 1}</span>}
                  </div>
                  <span className={`text-[11px] whitespace-nowrap ${done || active ? "text-slate-300" : "text-slate-600"}`}>{stage}</span>
                </div>
                {i < stages.length - 1 && (
                  <div className={`w-16 h-px mx-2 mb-5 transition-colors duration-300 ${activeStage > i ? "bg-[var(--accent-violet)]" : "bg-white/[0.1]"}`} />
                )}
              </div>
            );
          })}
        </div>
      </div>
      )}

      {/* Honest empty state — symbol has no transformation thesis yet.
          Still show REAL technical data (never a fabricated thesis). */}
      {notFound && (
        <div className="space-y-4 relative" data-testid="research-not-found">
          <div className="terminal-panel p-8 text-center">
            <HelpCircle size={28} className="text-slate-600 mx-auto mb-3" strokeWidth={1.4} />
            <div className="text-[15px] text-slate-200 font-medium mb-1">No transformation thesis for {data.symbol} yet</div>
            <p className="text-[13px] text-slate-500 max-w-xl mx-auto leading-relaxed">{data.message}</p>
            <p className="text-[12px] text-slate-600 mt-3">The thesis agent runs on curated discovery candidates. Pick a researched symbol above for a full evidence-based thesis.</p>
          </div>

          {data.technical && (
            <Panel title={`Live Technical Snapshot · ${data.symbol}`} testId="research-technical">
              <div className="flex items-center gap-2 mb-3">
                <span className="ai-badge">REAL DATA</span>
                <span className="text-[11px] text-slate-500 font-mono">
                  {data.technical.workspace_source === "snapshot_stale" ? "last snapshot" : "live compute"}
                  {data.technical.as_of ? ` · ${data.technical.as_of}` : ""}
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-3">
                {[
                  ["Score", data.technical.score],
                  ["Price", data.technical.price != null ? `₹${data.technical.price}` : "—"],
                  ["Change", data.technical.change_pct != null ? `${data.technical.change_pct}%` : "—"],
                  ["Setup", data.technical.setup || "—"],
                  ["Sector", data.technical.sector || "—"],
                  ["Risk", data.technical.risk_level || "—"],
                  ["RSI", data.technical.rsi ?? "—"],
                  ["ADX", data.technical.adx ?? "—"],
                ].map(([k, v]) => (
                  <div key={k}>
                    <div className="text-[10px] tracking-[0.14em] uppercase text-slate-600">{k}</div>
                    <div className="font-mono text-[14px] text-slate-200 mt-0.5">{v}</div>
                  </div>
                ))}
              </div>
              {data.technical.trade_plan && (
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-x-4 gap-y-3 mt-4 pt-4 border-t border-white/[0.06]">
                  {[
                    ["Entry", data.technical.trade_plan.entry_low],
                    ["Stop", data.technical.trade_plan.stop],
                    ["Target 1", data.technical.trade_plan.target1],
                    ["R/R", data.technical.trade_plan.rr_ratio],
                    ["Qty", data.technical.trade_plan.qty],
                  ].map(([k, v]) => (
                    <div key={k}>
                      <div className="text-[10px] tracking-[0.14em] uppercase text-slate-600">{k}</div>
                      <div className="font-mono text-[14px] text-slate-200 mt-0.5">{v ?? "—"}</div>
                    </div>
                  ))}
                </div>
              )}
              <Link
                to={`/stock/${data.symbol}`}
                className="inline-flex items-center gap-2 mt-4 px-3 h-8 border border-white/[0.12] rounded-sm text-[12px] text-slate-300 hover:border-white/[0.24] hover:text-white transition-colors"
                data-testid="research-open-workspace"
              >
                Open full Stock Workspace →
              </Link>
            </Panel>
          )}
        </div>
      )}

      {/* Results */}
      {showResults && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 relative stagger-in">
          <div className="lg:col-span-8 space-y-4">
            <Panel title={`Transformation Verdicts · ${data.name}`} testId="verdicts">
              <ul className="space-y-3">
                {data.verdicts?.map((v) => {
                  const Icon = verdictIcon[v.verdict] || HelpCircle;
                  return (
                    <li key={v.key} className="flex gap-3" data-testid={`verdict-${v.key}`}>
                      <div className={`w-6 h-6 rounded-sm border border-white/10 flex items-center justify-center shrink-0 ${verdictTone[v.verdict]}`}>
                        <Icon size={14} strokeWidth={2} />
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[11px] text-slate-500">{v.key}</span>
                          <span className="text-[13px] text-slate-200 font-medium">{v.question}</span>
                          <span className={`font-mono text-[10px] uppercase tracking-wider ml-auto ${verdictTone[v.verdict]}`}>{v.verdict}</span>
                        </div>
                        <p className="text-[12px] text-slate-500 mt-1 leading-relaxed">{v.evidence}</p>
                        {(v.source || v.confidence) && (
                          <div className="flex items-center gap-2 mt-1.5">
                            {v.source && (
                              <span className="flex items-center gap-1 text-[11px] text-slate-600" data-testid={`source-${v.key}`}>
                                <FileText size={11} strokeWidth={1.5} /> {v.source}
                              </span>
                            )}
                            {v.confidence && (
                              <span className={`font-mono text-[10px] uppercase tracking-wider ${confTone[v.confidence] || "text-slate-500"}`}>
                                · {v.confidence} confidence
                              </span>
                            )}
                          </div>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </Panel>

            <Panel title="Synthesis" testId="verdict-summary">
              <p className="text-[13px] text-slate-300 leading-relaxed">{data.verdict_summary}</p>
            </Panel>
          </div>

          <div className="lg:col-span-4 space-y-4">
            <div className="terminal-panel p-5 text-center" data-testid="transformation-score">
              <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-3">Transformation Score</div>
              <div className="relative inline-flex items-center justify-center">
                <svg width="120" height="120" className="-rotate-90">
                  <circle cx="60" cy="60" r="50" fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="8" />
                  <circle
                    cx="60" cy="60" r="50" fill="none" stroke="var(--accent-violet)" strokeWidth="8" strokeLinecap="round"
                    strokeDasharray={`${((data.transformation_score || 0) / 100) * 314} 314`}
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="font-mono text-3xl font-semibold text-white">{data.transformation_score}</span>
                  <span className="text-[10px] text-slate-500">/ 100</span>
                </div>
              </div>
              <div className="flex items-center justify-center gap-2 mt-3 flex-wrap">
                <span className={`inline-block px-3 py-1 border rounded-sm font-mono text-[12px] font-semibold ${conclusionTone[data.conclusion] || "decision-cautious"}`}>
                  {data.conclusion}
                </span>
                {data.ready_for_conviction && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 border rounded-sm font-mono text-[11px] font-semibold decision-go" data-testid="ready-badge">
                    <BadgeCheck size={12} /> READY · V2
                  </span>
                )}
              </div>
              <div className="text-[11px] text-slate-500 mt-3 font-mono">
                {data.yes_count}/{data.total_checks} YES · {data.unknown_count} UNKNOWN
              </div>
            </div>

            <Panel title="Evidence Coverage" testId="research-coverage">
              <div className="grid grid-cols-2 gap-x-4 gap-y-2">
                {Object.entries(data.coverage || {}).map(([k, ok]) => (
                  <div key={k} className="flex items-center gap-2 text-[12px]">
                    {ok ? <Check size={13} className="text-bull shrink-0" strokeWidth={2} /> : <X size={13} className="text-bear shrink-0" strokeWidth={2} />}
                    <span className="text-slate-400 capitalize">{k}</span>
                  </div>
                ))}
              </div>
              {data.generated_at && (
                <div className="text-[11px] text-slate-600 mt-3 pt-3 border-t border-white/[0.06] font-mono">
                  Generated {new Date(data.generated_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST
                </div>
              )}
            </Panel>

            <Panel title="Key Risks" testId="research-risks">
              <ul className="space-y-2">
                {data.risks?.map((r, i) => (
                  <li key={i} className="flex items-start gap-2 text-[12px] text-slate-400">
                    <ShieldAlert size={13} className="text-warn shrink-0 mt-0.5" strokeWidth={1.5} />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}
