export const Panel = ({ title, action, children, className = "", testId }) => (
  <section className={`terminal-panel ${className}`} data-testid={testId}>
    {title && (
      <header className="flex items-center justify-between px-4 h-9 border-b border-white/[0.06]">
        <h3 className="text-[11px] tracking-[0.16em] uppercase font-medium text-slate-400">{title}</h3>
        {action}
      </header>
    )}
    <div className="p-4">{children}</div>
  </section>
);

export const StatCard = ({ label, value, hint, tone = "default", testId, mono = true }) => {
  const toneCls = {
    default: "text-white",
    bull: "text-bull",
    bear: "text-bear",
    warn: "text-warn",
    cyan: "accent-cyan",
    violet: "accent-violet",
  }[tone];
  return (
    <div className="terminal-panel p-4" data-testid={testId}>
      <div className="text-[10px] tracking-[0.18em] uppercase text-slate-500 mb-2">{label}</div>
      <div className={`${mono ? "font-mono tabular-nums" : ""} text-xl font-medium ${toneCls}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-500 mt-1">{hint}</div>}
    </div>
  );
};

export const Skeleton = ({ h = 60, className = "" }) => (
  <div className={`terminal-panel animate-pulse ${className}`} style={{ height: h }} />
);
