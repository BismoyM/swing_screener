export default function Themes({ themes = [] }) {
  return (
    <div>
      <div className="text-[13px] font-semibold text-slate-200 mb-1">Structural Themes in the Current Universe</div>
      <div className="text-[11px] text-slate-500 italic mb-3">
        Sector themes are classified from <code className="text-slate-400">config.SECTOR_MAP</code> — they describe industry
        positioning, not measured financial outcomes. Business transformation score uses financial data only.
      </div>
      {themes.length === 0 && (
        <div className="text-[12px] text-slate-500 py-4">No sector-classified themes in the current universe.</div>
      )}
      {themes.map((t) => (
        <details key={t.type} className="mb-2 rounded-lg bg-white/[0.02] border border-white/[0.06] px-4 py-2.5">
          <summary className="cursor-pointer select-none text-[13px] font-semibold text-slate-200 hover:text-white">
            {t.title} <span className="text-slate-500 font-normal">— {t.count} companies</span>
          </summary>
          <div className="mt-2 text-[12px] text-slate-400 leading-relaxed">{t.description}</div>
          <div className="mt-2 text-[12px] text-slate-300">
            <b className="text-slate-400">Companies in this theme:</b> {t.companies.join(", ")}
          </div>
          <div className="mt-1.5 text-[10.5px] text-slate-600 italic">
            Note: Sector theme signals are SECTOR_CLASSIFIED — context only.
          </div>
        </details>
      ))}
    </div>
  );
}
