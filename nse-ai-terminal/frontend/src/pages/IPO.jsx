import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import { fmtNum, fmtPct } from "../lib/format";
import { Panel } from "../components/Panel";
import { PageHeader } from "./Market";

const statusTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("OPEN") || u.includes("LIVE")) return "text-bull";
  if (u.includes("UPCOMING") || u.includes("SOON")) return "text-warn";
  if (u.includes("CLOSED")) return "text-slate-500";
  return "text-slate-300";
};
const recTone = (s = "") => {
  const u = (s || "").toUpperCase();
  if (u.includes("APPLY") || u.includes("SUBSCRIBE")) return "text-bull bg-[rgba(16,185,129,0.1)]";
  if (u.includes("AVOID")) return "text-bear bg-[rgba(239,68,68,0.1)]";
  return "text-warn bg-[rgba(245,158,11,0.1)]";
};

function IpoCard({ ipo }) {
  return (
    <div className="terminal-panel p-3" data-testid={`ipo-${ipo.name}`}>
      <div className="flex items-start justify-between mb-2">
        <div className="min-w-0">
          <div className="text-[13px] text-white font-medium truncate">{ipo.name}</div>
          <div className={`text-[10px] tracking-[0.12em] uppercase ${statusTone(ipo.status)}`}>{ipo.status}</div>
        </div>
        <span className={`text-[9px] tracking-[0.1em] font-medium px-1.5 py-0.5 rounded-sm shrink-0 ${recTone(ipo.rec)}`}>{ipo.rec}</span>
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
        <Row label="Price Band" value={ipo.price_band} />
        <Row label="Dates" value={ipo.dates} />
        <Row label="GMP" value={`₹${ipo.gmp} (${fmtNum(ipo.gmp_pct, 0)}%)`} tone={ipo.gmp_pct >= 0 ? "text-bull" : "text-bear"} />
        <Row label="Est. Listing" value={`₹${fmtNum(ipo.est_listing, 0)}`} tone="text-bull" />
      </div>
    </div>
  );
}

const Row = ({ label, value, tone = "text-slate-300" }) => (
  <div>
    <div className="text-[9px] tracking-[0.12em] uppercase text-slate-600">{label}</div>
    <div className={`font-mono text-[12px] ${tone}`}>{value}</div>
  </div>
);

export default function IPO() {
  const { data, isLoading } = useQuery({ queryKey: ["ipo"], queryFn: endpoints.ipo });
  if (isLoading || !data) return <div className="p-4"><div className="h-96 terminal-panel animate-pulse" /></div>;

  return (
    <div className="p-4 min-h-full" data-testid="ipo-page">
      <PageHeader title="IPO Tracker" subtitle={`${data.mainboard?.length || 0} mainboard · ${data.sme?.length || 0} SME · GMP & listing intel`} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-4">
        <Panel title="Mainboard" testId="ipo-mainboard">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.mainboard?.map((ipo) => <IpoCard key={ipo.name} ipo={ipo} />)}
          </div>
        </Panel>
        <Panel title="SME" testId="ipo-sme">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.sme?.map((ipo) => <IpoCard key={ipo.name} ipo={ipo} />)}
          </div>
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8">
          <Panel title="Recent Listings" className="p-0" testId="ipo-recent">
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-[10px] tracking-[0.14em] uppercase text-slate-500 border-b border-white/[0.08]">
                  <th className="px-3 py-2 text-left font-medium">Company</th>
                  <th className="px-3 py-2 text-right font-medium">IPO Price</th>
                  <th className="px-3 py-2 text-right font-medium">Listing</th>
                  <th className="px-3 py-2 text-right font-medium">LTP</th>
                  <th className="px-3 py-2 text-right font-medium">Listing Gain</th>
                  <th className="px-3 py-2 text-right font-medium">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {data.recent?.map((r) => (
                  <tr key={r.name} className="border-b border-white/[0.04] hover:bg-[var(--bg-elevated)]">
                    <td className="px-3 py-2 text-left text-[12px] text-white font-medium">{r.name}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-400 tabular-nums">₹{fmtNum(r.ipo_price, 0)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-300 tabular-nums">₹{fmtNum(r.listing_price, 0)}</td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-200 tabular-nums">₹{fmtNum(r.live_price)}</td>
                    <td className={`px-3 py-2 text-right font-mono text-[12px] tabular-nums ${r.listing_gain >= 0 ? "text-bull" : "text-bear"}`}>{fmtPct(r.listing_gain)}</td>
                    <td className="px-3 py-2 text-right text-[11px] text-slate-300">{r.verdict}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
        <div className="lg:col-span-4">
          <Panel title="Watchlist" testId="ipo-watchlist">
            <div className="flex flex-wrap gap-2">
              {data.watchlist?.map((w) => (
                <span key={w} className="setup-chip">{w}</span>
              ))}
            </div>
            {data.note && <p className="text-[11px] text-slate-500 leading-relaxed mt-3 border-t border-white/[0.06] pt-3">{data.note}</p>}
          </Panel>
        </div>
      </div>
    </div>
  );
}
