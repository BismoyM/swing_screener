export const FreshnessPill = ({ isLive, ageStr, seconds }) => {
  // Live market → FRESH; otherwise data is the last EOD snapshot (truthful age).
  let state, text;
  if (isLive) {
    state = "green";
    text = "LIVE";
  } else if (ageStr != null) {
    state = "amber";
    text = "EOD";
  } else if (seconds != null) {
    state = seconds < 60 ? "green" : seconds < 300 ? "amber" : "red";
    text = state === "green" ? "FRESH" : state === "amber" ? "WARNING" : "STALE";
  } else {
    state = "amber";
    text = "EOD";
  }
  const detail = ageStr != null ? ageStr : seconds != null ? `${seconds}s` : "";
  return (
    <div
      className="flex items-center gap-2 px-2 h-7 border border-white/[0.08] rounded-sm text-[10px] tracking-[0.14em] uppercase text-slate-400"
      data-testid="freshness-pill"
    >
      <span className={`freshness-dot ${state}`}></span>
      <span className="font-mono text-slate-300">{text}</span>
      {detail && <span className="font-mono text-slate-500">· {detail}</span>}
    </div>
  );
};
