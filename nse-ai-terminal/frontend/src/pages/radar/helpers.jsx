// Shared primitives for the Multibagger Radar subtabs. Colours mirror the
// Streamlit dashboard (tab_multibagger_radar.py) so the two frontends match.

export const CLASS_COLOR = {
  EARLY_TRANSFORMATION: "#2196F3",
  ACCELERATING: "#4CAF50",
  SCALING: "#FF9800",
  WATCH: "#9E9E9E",
  HIGH_RISK: "#F44336",
  INSUFFICIENT_DATA: "#607D8B",
};

export const EQ_LABEL = {
  REPORTED: "REPORTED",
  DERIVED: "DERIVED (financial)",
  SECTOR_CLASSIFIED: "SECTOR (theme only)",
  UNAVAILABLE: "DATA UNAVAILABLE",
};
export const EQ_COLOR = {
  REPORTED: "#4CAF50",
  DERIVED: "#2196F3",
  SECTOR_CLASSIFIED: "#FF9800",
  UNAVAILABLE: "#9E9E9E",
};

export const ANSWER_COLOR = { YES: "#4CAF50", NO: "#F44336", UNKNOWN: "#9E9E9E" };

export const PILLARS = [
  ["score_business_transformation", "Business Transformation (30%)", "#2196F3"],
  ["score_earnings_inflection", "Earnings Inflection (20%)", "#4CAF50"],
  ["score_runway_proxy", "Size/Theme Runway Proxy (15%)", "#9C27B0"],
  ["score_valuation", "Valuation (10%)", "#FF9800"],
  ["score_market_attention", "Market Attention (15%)", "#00BCD4"],
  ["score_risk", "Risk (10% inverted)", "#F44336"],
];

export const MEDALS = { 1: "🥇", 2: "🥈", 3: "🥉" };

// Optional-value formatter (mirrors _fmt_optional).
export const fo = (v, { dec = 1, suffix = "", prefix = "", na = "N/A" } = {}) =>
  v === null || v === undefined || (typeof v === "number" && Number.isNaN(v))
    ? na
    : `${prefix}${Number(v).toFixed(dec)}${suffix}`;

export const Stars = ({ n = 0 }) => (
  <span style={{ color: "#FFD700", letterSpacing: "1px" }}>{"⭐".repeat(Math.max(0, Math.min(5, n || 0)))}</span>
);

export const Pill = ({ children, color = "#777", solid = false, style }) => (
  <span
    style={{
      background: solid ? color : `${color}22`,
      color: solid ? "#fff" : color,
      border: solid ? "none" : `1px solid ${color}55`,
      padding: "3px 10px",
      borderRadius: 12,
      fontSize: 11,
      fontWeight: 600,
      whiteSpace: "nowrap",
      ...style,
    }}
  >
    {children}
  </span>
);

export const SectionHeader = ({ icon, title, color = "#888" }) => (
  <div className="flex items-center gap-2 mt-5 mb-2">
    {icon && <span className="text-[13px]">{icon}</span>}
    <span className="text-[11px] font-bold tracking-[0.12em] uppercase" style={{ color }}>
      {title}
    </span>
  </div>
);

// Compact metric tile used by Deep Dive.
export const Metric = ({ label, value, hint }) => (
  <div className="border border-white/[0.06] rounded-sm px-3 py-2 bg-white/[0.02]">
    <div className="text-[10px] tracking-[0.12em] uppercase text-slate-500">{label}</div>
    <div className="font-mono tabular-nums text-[15px] text-white mt-0.5">{value}</div>
    {hint && <div className="text-[10px] text-slate-500 mt-0.5 leading-snug">{hint}</div>}
  </div>
);

// Horizontal score bar used by Six Pillar Scores.
export const Bar = ({ label, value, color }) => (
  <div className="mb-2">
    <div className="flex justify-between text-[11px] text-slate-400 mb-1">
      <span>{label}</span>
      <span className="font-mono tabular-nums text-slate-300">{value}</span>
    </div>
    <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
      <div className="h-full rounded-full" style={{ width: `${Math.max(0, Math.min(100, value))}%`, background: color }} />
    </div>
  </div>
);
