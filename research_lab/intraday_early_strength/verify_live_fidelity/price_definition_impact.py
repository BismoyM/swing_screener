"""
price_definition_impact.py -- sensitivity of the chosen config to two live data definitions:
  (1) prior close = NSE OFFICIAL close (what Angel's quote 'close' field carries) instead of the
      last 5-min bar close.  Approximated as the volume-weighted typical price of the 15:00-15:25
      bars for stocks, mean typical price of those bars for NIFTY.
  (2) ranking price = OPEN of the 10:15 bar (what a quote fetched at 10:15:0x sees) instead of
      the 10:10 bar close.
Entry/exit/stop logic unchanged (lab sim_trade).  OFFLINE; writes nothing but stdout.
"""
import os, sys, socket
def _b(*a, **k):
    raise RuntimeError("network blocked")
socket.socket.connect = _b
socket.create_connection = _b
HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, LAB)
import numpy as np
import early_strength_lab as L

CFG = L.parse_name("t1015_pc_all_k3_atr3_ratchet")


def picks_and_metrics(data):
    out = {}
    for split, rng in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        tr = L.run(data, CFG, L.day_index(data, rng))
        out[split] = (L.metrics(tr), tr.groupby("date").sym.apply(lambda x: ",".join(x)))
    return out


def main():
    data = L.Data()
    base = picks_and_metrics(data)
    # (1) official-close proxy
    tp = (data.H + data.L + data.C) / 3.0
    sl = slice(69, 75)                       # 15:00 .. 15:25 bars
    with np.errstate(all="ignore"):
        vw = np.nansum(tp[:, sl, :] * data.V[:, sl, :], axis=1) / np.nansum(np.where(np.isnan(tp[:, sl, :]), 0, data.V[:, sl, :]), axis=1)
    vw[~np.isfinite(vw)] = np.nan
    ntp = (data.NH + data.NL + data.NC) / 3.0
    nvw = np.nanmean(ntp[:, sl], axis=1)
    pc0, npc0 = data.pc.copy(), data.npc.copy()
    data.pc = np.vstack([np.full((1, data.S), np.nan), vw[:-1]])
    data.pc = np.where(np.isnan(data.pc), pc0, data.pc)
    data.npc = np.concatenate([[np.nan], nvw[:-1]])
    off = picks_and_metrics(data)
    diff = np.abs(data.pc / pc0 - 1)
    print("official-close proxy vs last 5m close: median |diff| %.3f%%, p90 %.3f%%" % (
        100 * np.nanmedian(diff), 100 * np.nanpercentile(diff, 90)))
    data.pc, data.npc = pc0, npc0
    # (2) rank on the 10:15 open
    C0, NC0 = data.C.copy(), data.NC.copy()
    dec, e = L.DEC_SLOTS["1015"], L.DEC_SLOTS["1015"] + 1
    data.C = data.C.copy(); data.NC = data.NC.copy()
    data.C[:, dec, :] = np.where(np.isnan(data.O[:, e, :]), data.C[:, dec, :], data.O[:, e, :])
    data.NC[:, dec] = np.where(np.isnan(data.NO[:, e]), data.NC[:, dec], data.NO[:, e])
    opn = picks_and_metrics(data)
    data.C, data.NC = C0, NC0
    for name, res in (("official prior close", off), ("rank on 10:15 open", opn)):
        for split in ("IS", "OOS"):
            mb, kb = base[split]
            mv, kv = res[split]
            both = kb.index.intersection(kv.index)
            same = int((kb[both] == kv[both]).sum())
            sset = int(sum(set(a.split(",")) == set(b.split(",")) for a, b in zip(kb[both], kv[both])))
            print("%-22s %s: base n=%d net=%+.0f pf=%.3f | variant n=%d net=%+.0f pf=%.3f | same picks (order) %d/%d, same set %d/%d" % (
                name, split, mb["n"], mb["net"], mb["pf"], mv["n"], mv["net"], mv["pf"], same, len(both), sset, len(both)))


if __name__ == "__main__":
    main()
