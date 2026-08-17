export const fmtINR = (n, opts = {}) => {
  if (n === null || n === undefined || isNaN(n)) return "—";
  const { compact = false, decimals = 2, sign = false } = opts;
  const abs = Math.abs(n);
  let out;
  if (compact) {
    if (abs >= 1e7) out = `${(n / 1e7).toFixed(decimals)}Cr`;
    else if (abs >= 1e5) out = `${(n / 1e5).toFixed(decimals)}L`;
    else if (abs >= 1e3) out = `${(n / 1e3).toFixed(decimals)}K`;
    else out = n.toFixed(decimals);
  } else {
    out = n.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }
  if (sign && n > 0) out = `+${out}`;
  return `₹${out}`;
};

export const fmtPct = (n, decimals = 2) => {
  if (n === null || n === undefined || isNaN(n)) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(decimals)}%`;
};

export const fmtNum = (n, decimals = 2) => {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return n.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
};

export const changeColor = (n) => (n > 0 ? "text-bull" : n < 0 ? "text-bear" : "text-slate-400");

export const timeAgo = (iso) => {
  if (!iso) return "—";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
};
