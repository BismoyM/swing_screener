import { useEffect, useRef, useState } from "react";
import { useLivePrice } from "../lib/useLivePrice";

export function LivePrice({ symbol, prevClose, decimals = 2, showChg = false, className = "" }) {
  const prices = useLivePrice();
  const ltp = prices[symbol] ?? null;
  const elRef = useRef(null);
  const prevRef = useRef(null);
  const [dir, setDir] = useState(null); // "up" | "down" | null

  useEffect(() => {
    if (ltp === null) return;
    const prev = prevRef.current;
    prevRef.current = ltp;
    if (prev === null || prev === ltp) return;

    const isUp = ltp > prev;
    setDir(isUp ? "up" : "down");

    // brief background flash
    if (elRef.current) {
      const cls = isUp ? "tick-up" : "tick-down";
      const el = elRef.current;
      el.classList.remove("tick-up", "tick-down");
      void el.offsetWidth;
      el.classList.add(cls);
      const t = setTimeout(() => el.classList.remove(cls), 400);
      return () => clearTimeout(t);
    }
  }, [ltp]);

  if (ltp === null) {
    return <span className={`font-mono tabular-nums text-slate-400 ${className}`}>—</span>;
  }

  // Persistent color: green if last tick was up, red if down, white if no tick yet
  const priceCls = dir === "up" ? "text-bull" : dir === "down" ? "text-bear" : "text-slate-200";

  const chg = prevClose ? ((ltp - prevClose) / prevClose) * 100 : null;
  const chgCls = chg == null ? "" : chg > 0 ? "text-bull" : chg < 0 ? "text-bear" : "text-slate-400";

  return (
    <span ref={elRef} className={`font-mono tabular-nums ${priceCls} ${className}`}>
      {ltp.toLocaleString("en-IN", {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      })}
      {showChg && chg != null && (
        <span className={`ml-1 text-[11px] ${chgCls}`}>
          {chg > 0 ? "▲" : "▼"}
          {Math.abs(chg).toFixed(2)}%
        </span>
      )}
    </span>
  );
}
