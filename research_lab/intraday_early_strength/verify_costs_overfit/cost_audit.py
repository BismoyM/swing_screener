"""cost_audit.py -- independent re-derivation of charges + slippage for every trade in the
lab's trade CSVs (read-only; scratch output only to this folder).

Checks:
  * charges are computed on BOTH legs at the SLIPPED fills (entry*(1+s), exit*(1-s))
  * slippage is adverse on both legs (long: pay up on entry, give up on exit)
  * net == shares*(exit_fill-entry_fill) - charges
  * cost per trade in bps of notional
"""
import os, sys
import numpy as np
import pandas as pd

LAB = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength"
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

SLIP = 0.0003
N = "t1015_pc_all_k3_atr3_ratchet"


def indep_charges(buy_px, sell_px, sh):
    """Hand-written NSE intraday equity schedule (independent of the engine function)."""
    bv, sv = buy_px * sh, sell_px * sh
    to = bv + sv
    brk = min(0.0003 * bv, 20.0) + min(0.0003 * sv, 20.0)
    stt = 0.00025 * sv
    exch = 0.0000325 * to
    ipft = 0.000001 * to
    sebi = 0.000001 * to
    stamp = 0.00003 * bv
    gst = 0.18 * (brk + exch + ipft)
    return brk + stt + exch + ipft + sebi + stamp + gst


for split in ("IS", "OOS"):
    t = pd.read_csv(os.path.join(LAB, f"trades_{split}_{N}.csv"))
    # entry/exit are rounded to 2dp in the CSV; reconstruct raw from gross/shares for exactness
    raw_entry = t["entry"].values
    raw_exit = raw_entry + t["gross"].values / t["shares"].values
    ef, xf = raw_entry * (1 + SLIP), raw_exit * (1 - SLIP)
    sh = t["shares"].values
    ch_eng = np.array([calculate_intraday_charges(a, b, s)["total"] for a, b, s in zip(ef, xf, sh)])
    ch_ind = np.array([indep_charges(a, b, s) for a, b, s in zip(ef, xf, sh)])
    ch_unslipped = np.array([calculate_intraday_charges(a, b, s)["total"]
                             for a, b, s in zip(raw_entry, raw_exit, sh)])
    net_re = sh * (xf - ef) - ch_eng
    slip_re = sh * (ef - raw_entry) + sh * (raw_exit - xf)
    notional = raw_entry * sh
    print(f"===== {split}  n={len(t)}")
    print(f"  max |charges(csv) - engine(slipped fills)| = {np.abs(t['charges'].values - ch_eng).max():.4f}")
    print(f"  max |engine - independent schedule|        = {np.abs(ch_eng - ch_ind).max():.4f}")
    print(f"  charges on slipped vs unslipped fills: mean {ch_eng.mean():.3f} vs {ch_unslipped.mean():.3f}")
    print(f"  max |net(csv) - recomputed|                = {np.abs(t['net'].values - net_re).max():.4f}")
    print(f"  max |slip_cost(csv) - recomputed|          = {np.abs(t['slip_cost'].values - slip_re).max():.4f}")
    print(f"  slip_cost >0 on every trade (adverse both legs): {(t['slip_cost'] > 0).all()}")
    print(f"  notional: mean {notional.mean():,.0f}  min {notional.min():,.0f}  max {notional.max():,.0f}")
    print(f"  charges/trade mean Rs{ch_eng.mean():.1f} = {1e4 * (ch_eng / notional).mean():.2f} bps of notional; "
          f"slippage Rs{slip_re.mean():.1f} = {1e4 * (slip_re / notional).mean():.2f} bps; "
          f"total round-trip cost {1e4 * ((ch_eng + slip_re) / notional).mean():.2f} bps")
    print(f"  gross Rs{t['gross'].sum():,.0f}  charges Rs{ch_eng.sum():,.0f}  slippage Rs{slip_re.sum():,.0f}  "
          f"net Rs{t['net'].sum():,.0f}  -> costs eat {100 * (ch_eng.sum() + slip_re.sum()) / t['gross'].sum():.0f}% of gross")
    print(f"  gross bps/trade {1e4 * (t['gross'].values / notional).mean():.1f}; "
          f"net bps/trade {1e4 * (t['net'].values / notional).mean():.1f}")
    # brokerage cap binding?
    print(f"  trades where Rs20 brokerage cap binds on buy leg: {(0.0003 * ef * sh > 20).sum()}")
    # stop-distance distribution (live sizing differs when 3*ATR% > 2000/66000 = 3.03%)
    sd = 1 - t["stop0"].values / raw_entry
    print(f"  initial stop distance: median {100*np.median(sd):.2f}%  p90 {100*np.percentile(sd,90):.2f}%  "
          f"max {100*sd.max():.2f}%  share >3.03% (live 1%-risk sizing would shrink notional): "
          f"{100*(sd > 2000/66000).mean():.1f}%  at 5% floor: {100*(sd > 0.0499).mean():.1f}%")
    print("  exit reasons:", t["reason"].value_counts().to_dict())
