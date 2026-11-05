"""write_prereg.py -- writes prereg.json before any P&L.   ai_assisted: true"""
import os, sys, json
from datetime import datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sec_lib as L
p = os.path.join(HERE, 'prereg.json')
if os.path.exists(p):
    raise SystemExit('exists')
json.dump(dict(
    ai_assisted=True, written_at=datetime.now().isoformat(timespec='seconds'),
    family='stock-option event-premium (IV crush) from IV term structure',
    seen_before=['explore.py/explore2.py: R distribution (RELIANCE), timings', 'smoke_test.py: credits, widths, max loss/lot, margin/lot of 5 names IS, no P&L'],
    axes=dict(thr=L.THRS, struct=L.STRUCTS, rexit=L.REXITS, hold=L.HOLDS),
    configs=[g['id'] for g in L.grid()],
    fixed=dict(signal='R=iv_front/iv_next (kit features, B76 trading-day clock) >= thr; nsess_front 6..25; top-40 liquid universe (strictly prior sessions); no glitch; ca_front False; kit corporate-action reject + +/-1 day guard',
               structure='fly: short ATM CE+PE at strike nearest fwd_front, wings nearest K0 +/- w*move (w .75/1.0); condor: shorts nearest F +/- 0.5 move, wings a further 0.5 move; move=fwd*iv_front*sqrt(nsess/252); require net credit',
               exit='first session after entry with R<rexit (same expiry) or held>=hold sessions, at first day with clean marks on all legs; stop 2x credit at close (not entry day); kit forced exit 4 sessions pre-expiry; window end closes at marks',
               costs='kit: stock slippage max(3%,Rs0.10) per leg per fill; dated charges + 0.15% sale STT 2026-04+; Rs20/order',
               liquidity='kit trade_loose screen, vol>=25 lots, OI>=50 lots on entry; exits on clean marks',
               portfolio=f'ok.allocate sizing=max_loss risk_budget={L.RISK_BUDGET}, max_loss_cap 15000, margin_cap 180000, one per underlying, priority highest R first',
               windows='IS 2021-01-01..2023-12-31 and OOS 2024-01-01..2026-09-18 simulated separately'),
    selection='IS only: among configs meeting IS win>=70, pct/yr>=10, maxDD<=40000, worst month>=-20000, >=20 trades/yr, all 3 IS years profitable -> max IS net; else among IS win>=70 & net>0 -> max IS net; else max IS net. Ties by id.',
    pass_bar='task PASS BAR criteria 1-6 verbatim; NEAR_MISS = c1 and net>0 both periods; else FAIL',
    code_sha256=L.sha256_files()), open(p, 'w'), indent=1)
print('written')
