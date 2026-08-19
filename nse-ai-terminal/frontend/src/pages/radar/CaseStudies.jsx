// Static educational content — mirrors _render_case_studies (tab_multibagger_radar.py).
const PATTERNS = [
  {
    title: "Pattern 1: Revenue Acceleration + Sector Theme",
    rows: [
      ["WHAT IS CHANGING?", "Revenue grew 28% YoY (DERIVED), EBITDA margin expanded 3pp (DERIVED), Defence Indigenisation (SECTOR_CLASSIFIED)"],
      ["BUSINESS QUALITY", "ROE 18%, D/E 0.3, FCF positive"],
      ["MARKET CONFIRMATION", "OUR 72, RSI 58, Vol ratio 2.1x, above 200DMA"],
      ["WHAT TO WATCH", "Order book confirmation (currently DATA_UNAVAILABLE), sustained margin in next quarter"],
    ],
  },
  {
    title: "Pattern 2: Turnaround (PAT Negative → Positive)",
    rows: [
      ["WHAT IS CHANGING?", "PAT moved from −₹25Cr to +₹18Cr (DERIVED = HIGH confidence)"],
      ["BUSINESS QUALITY", "D/E falling but still 1.8x, FCF marginal"],
      ["MARKET CONFIRMATION", "OUR 45, still below 200DMA"],
      ["WHAT TO WATCH", "D/E reduction, FCF turning positive, 3 consecutive profitable quarters"],
    ],
  },
  {
    title: "Pattern 3: Sector Theme Only (No Financial Confirmation Yet)",
    rows: [
      ["WHAT IS CHANGING?", "Renewable Energy Sector (SECTOR_CLASSIFIED), no financial transformation detected"],
      ["Classification", "WATCH (not EARLY_TRANSFORMATION — business score too low)"],
      ["WHAT TO WATCH", "Revenue acceleration threshold not yet met; needs financial confirmation before upgrading"],
    ],
  },
];

export default function CaseStudies() {
  return (
    <div>
      <div className="text-[14px] font-semibold text-slate-100 mb-1">How to Read a Multibagger Radar Company</div>
      <div className="text-[12px] text-slate-500 mb-4">
        These examples illustrate the three-section framework using generic patterns. They are not recommendations.
      </div>
      {PATTERNS.map((p) => (
        <div key={p.title} className="rounded-lg bg-white/[0.02] border border-white/[0.06] px-4 py-3 mb-3">
          <div className="text-[13px] font-bold text-slate-200 mb-2">{p.title}</div>
          {p.rows.map(([k, v]) => (
            <div key={k} className="text-[12px] text-slate-400 leading-relaxed mb-1">
              <b className="text-slate-300">{k}</b> — {v}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
