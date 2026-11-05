"""
validate_build.py -- validation (e): runtime, memory and size of the full cache build (build_log.csv),
plus completeness checks of chains/ and features/.  No P&L.

ai_assisted: true
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import optkit as ok                                          # noqa: E402

OUT = os.path.join(KIT, "validation")


def main():
    os.makedirs(OUT, exist_ok=True)
    log = pd.read_csv(os.path.join(KIT, "build_log.csv"))
    log = log.drop_duplicates("symbol", keep="last")
    lines = ["VALIDATION (e): cache build runtime / memory", "ai_assisted: true", ""]
    err = log[log.get("error", pd.Series(index=log.index, dtype=object)).notna()] if "error" in log else log.iloc[0:0]
    okl = log[log["rows"].notna()] if "rows" in log else log
    lines.append(f"symbols built: {len(okl)} / {len(ok.all_symbols())} expected; errors: {len(err)}")
    if len(err):
        lines.append(err[["symbol", "error"]].to_string(index=False))
    okl = okl.assign(total_sec=okl["chain_sec"] + okl["feat_sec"])
    lines.append(f"total build time {okl['total_sec'].sum() / 60:.1f} min (chain {okl['chain_sec'].sum() / 60:.1f}, "
                 f"features {okl['feat_sec'].sum() / 60:.1f}); median per stock {okl.loc[~okl['symbol'].isin(ok.INDICES), 'total_sec'].median():.1f}s")
    lines.append(f"process peak RSS (ru_maxrss, cumulative over the single build process): {okl['peak_rss_mb'].max():.0f} MB; "
                 f"RSS after each symbol: median {okl['rss_mb'].median():.0f} MB, max {okl['rss_mb'].max():.0f} MB")
    lines.append("slowest / largest:")
    lines.append(okl.sort_values("total_sec", ascending=False).head(8)[
        ["symbol", "rows", "contracts", "chain_sec", "feat_sec", "rss_mb", "peak_rss_mb", "chain_mb"]].to_string(index=False))
    ch = glob.glob(os.path.join(ok.CHAIN_DIR, "*.parquet"))
    ft = [p for p in glob.glob(os.path.join(ok.FEAT_DIR, "*.parquet")) if not os.path.basename(p).startswith("_")]
    lines.append(f"chains/: {len(ch)} files, {sum(os.path.getsize(p) for p in ch) / 1e6:.0f} MB; total rows "
                 f"{int(okl['rows'].sum()):,}")
    lines.append(f"features/: {len(ft)} files, {sum(os.path.getsize(p) for p in ft) / 1e6:.1f} MB")
    # feature completeness
    rows = []
    for p in ft:
        f = pd.read_parquet(p, columns=["symbol", "kind", "iv_front", "iv_next", "rv20", "opt_turnover_rs", "lot_front"])
        rows.append(dict(symbol=f["symbol"].iloc[0], kind=f["kind"].iloc[0], days=len(f),
                         iv_front_ok=f["iv_front"].notna().mean(), iv_next_ok=f["iv_next"].notna().mean(),
                         rv20_ok=f["rv20"].notna().mean(), lot_ok=f["lot_front"].notna().mean()))
    q = pd.DataFrame(rows)
    lines.append("feature coverage (share of symbol-days with a value):")
    lines.append(q.groupby("kind")[["days", "iv_front_ok", "iv_next_ok", "rv20_ok", "lot_ok"]].describe(
        percentiles=[.05, .5]).T.round(3).to_string())
    low = q[q["iv_front_ok"] < 0.9].sort_values("iv_front_ok")
    lines.append(f"symbols with iv_front coverage < 90%: {len(low)} -> " +
                 ", ".join(f"{r.symbol} {r.iv_front_ok:.2f} ({r.days}d)" for r in low.head(20).itertuples()))
    if os.path.exists(ok.TURNOVER_CACHE):
        t = ok._turnover_frame()
        lines.append(f"turnover panel: {t.shape[0]} dates x {t.shape[1]} symbols")
        for d in ("2021-06-01", "2023-06-01", "2025-06-02"):
            u = ok.liquid_universe(d, n=10)
            lines.append(f"  liquid_universe({d}, 10): " + ", ".join(f"{s}({sec})" for s, sec in zip(u["symbol"], u["sector"])))
        sm = ok.sector_map()
        stocks = [s for s in t.columns if s not in ok.INDICES]
        lines.append(f"  sector map (config.SECTOR_MAP + renames + supplement) covers {sum(s in sm for s in stocks)}/{len(stocks)} stocks")
    txt = "\n".join(lines)
    with open(os.path.join(OUT, "build_validation.txt"), "w") as fh:
        fh.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
