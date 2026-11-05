"""write_prereg.py -- writes prereg.json BEFORE any P&L.   ai_assisted: true"""
import hashlib, json, os, sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msp_lib as L
p = os.path.join(L.HERE, "prereg.json")
assert not os.path.exists(p)
files = ["msp_lib.py", "run_period.py", "run_is.py", "run_oos.py", "write_prereg.py", "structure_check.py", "structure_check2.py"]
pre = dict(
    ai_assisted=True, written_at=datetime.now().isoformat(timespec="seconds"),
    family="Put credit spreads on 12-1 month momentum leaders (F&O stocks), NIFTY > 200-DMA regime",
    seen_before=["structure_check.out (rebalance dates, regime-on months 31/36 IS, 22/32 OOS, strike/credit/liquidity "
                 "pass rates, entry-day credit/width)", "structure_check2.out: the task's 0.5-SD wing gives a 1-lot max "
                 "loss median Rs25k, only ~11% of candidates fit the Rs15k cap -> top-5 would trade ~0-1 times/yr. A "
                 "'step' wing (next liquid strike) axis was therefore added and the risk-budget axis dropped. No P&L seen."],
    rebalance="first session after each NIFTY monthly expiry on which the NIFTY front monthly has <= 22 sessions left",
    regime="official NIFTY close (yahoo_daily) on the entry date > SMA200 of closes up to that day",
    universe="ok.liquid_universe(entry, n=60): top 60 F&O stocks by trailing 60-session option premium turnover (strictly before)",
    momentum="12-1: P(t-21 sessions)/P(t-252)-1; P = momentum_enhance adj_close, chain-linked before 2021-01-04 with yahoo adjusted closes",
    structure="stock's own front monthly with 12..22 sessions; SD = fwd x ATM IV(trading clock) x sqrt(sessions/252); short put nearest "
              "fwd - k SD; wing 'sd' = nearest short - 0.5 SD, 'step' = next liquid strike below short (<= 2 steps); every leg "
              "trade_loose screen, vol >= 25 lots, OI >= 50 lots; skip on CA within +/-1 day of the life window (kit also skips CA in life)",
    exits="profit-take pt x credit, stop at loss 2 x credit (close-checked from the day after entry), forced exit at first session "
          "with <= 4 sessions to expiry; window end closes at marks",
    sizing="kit allocate sizing='max_loss' budget Rs15k (lots = floor(15000 / 1-lot max loss), cut to free margin), margin cap "
           "Rs1.8L, one position per name, priority = momentum rank (best first)",
    grid=dict(K=L.GRID_K, short_sd=L.GRID_SD, pt=L.GRID_PT, wing=L.GRID_WING, stop_mult=L.STOP_MULT),
    config_ids=[c["id"] for c in L.CONFIGS],
    controls=dict(bottom="same config on the K lowest-momentum names of the same universe/regime",
                  random="same config on K seeded-random universe names (seeds 0..19, sha256(seed|date) permutation)",
                  claim="momentum adds value if pick net > bottom AND > median random in BOTH periods"),
    selection_rule="IS only: maximise number of IS criteria met (c1 win>=70%, c2 >=10%/yr, c3 >=2 of 3 IS years profitable, "
                   "c4 maxDD >= -40k and worst month >= -20k, c5 >=20 trades/yr); tie-break higher IS net, then id",
    pass_bar=["1 win>=70% IS and OOS", "2 net >=10%/yr on Rs2L IS and OOS", "3 profitable in >=5 of 2021..2026",
              "4 maxDD (daily MTM) <= Rs40k and worst month >= -Rs20k each period", "5 >=20 trades/yr each period",
              "6 OOS net>0 at 2x slippage and majority of one-step neighbours OOS net>0 (post-pick)"],
    near_miss="criterion 1 holds and net > 0 both periods but some of 2-6 fail; else FAIL",
    periods=dict(IS=list(L.ok.IS_RANGE), OOS=list(L.ok.OOS_RANGE)),
    code_sha256={f: L.sha256(f) for f in files},
)
json.dump(pre, open(p, "w"), indent=1)
print(json.dumps(pre["code_sha256"], indent=1))
