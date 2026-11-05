"""
optkit.py -- shared STOCK + INDEX options research kit for options round 5
(/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit).   ai_assisted: true

Outcome-free: the kit computes no strategy P&L by itself.  Strategies build candidate positions, the kit
simulates, allocates and reports them.

RUN / IMPORT
    cd /root/Bismoy_new/bismoy/swing_screener && HOME=/root/Bismoy_new/bismoy nice -n 10 venv/bin/python3 -B <script>
    import sys; sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit")
    import optkit as ok
  Tests:   ... venv/bin/python3 -B -m pytest -q research_lab/options_r5/kit/tests_optkit.py -p no:cacheprovider
  Rebuild: ... venv/bin/python3 -B research_lab/options_r5/kit/optkit.py build --all   (or --symbols A B)

FILES (kit folder)
  chains/<SYM>.parquet    cleaned option rows (profile "kit"), ALL expiries, 302 underlyings = 298 F&O
                          stocks + NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY (NIFTYFPI / NIFTYNXT50 skipped).
                          Contract metadata (monthly list, re-dating, FSP, corporate actions, lot
                          revisions, spot) lives in the parquet schema -> ok.chain_meta(sym), ok.contracts(sym)
  features/<SYM>.parquet  one row per option-data date (FEATURE_COLUMNS)
  features/_turnover_panel.parquet   dates x symbols option premium turnover (liquid_universe)
  features/_sessions.json trading-session calendar used for every sessions/252 clock
  validation/*.txt        outputs of validate_round3.py, validate_iv.py, validate_parity.py,
                          validate_ca.py, validate_build.py;  build_log.csv = per-symbol build time / RSS

CONVENTIONS AND GOTCHAS
  1. Dates are ISO strings ('2024-03-28') everywhere.  Data: 2021-01-01 .. 2026-09-18.  IS = 2021-01-01 ..
     2023-12-31, OOS = 2024-01-01 .. 2026-09-18 (ok.IS_RANGE / ok.OOS_RANGE).
  2. Prices are day-d SETTLES (last-30-min VWAP if traded near the close, NSE theoretical price
     otherwise).  Decisions on day d may use day-d data and enter at day-d settle (round-3 convention).
  3. On its expiry day an expiring contract's `settle` column holds the UNDERLYING settlement price
     (constant across strikes).  Those rows are NOT in chains; the value is the FSP
     (chain_meta(sym)["fsp"][expiry]) used for index cash settlement.
  4. `e` is the RE-DATED expiry (NSE moved expiry weekdays / holiday shifts; one contract appeared under
     two labels -> merged, bmc_lib rule); `e_raw` keeps the original label.
  5. Monthly expiry = per calendar month the label listed longest (bmc rule).  Stocks only have
     monthlies; index chains also carry weeklies (`monthly` column).
  6. features `front` / `next` = first / second monthly expiry STRICTLY AFTER the date (on an expiry day
     `front` is next month).  The round-3 engine used "nearest monthly >= d" -- Chain.front(d, strict=False).
  7. IV = Black-76 on the put-call-parity forward of (d, e); volatility clock = trading sessions / 252
     (sessions strictly after d up to and including expiry; bhavcopy dates U Yahoo NIFTY dates, which
     adds 2021-03-30 and the 2025-02-01 Saturday session); discounting = calendar days / 365 at 6.5%.
     delta = forward delta (N(d1), N(d1) - 1).  RV = 20-session close-to-close stdev x sqrt(252).
  8. Spot: spot_raw = underlying_panel close (2021-23 = PCP reconstruction with rare glitches, 2024+
     published).  spot_adj = momentum_enhance/adj_close (glitch-fixed, split/bonus/demerger adjusted);
     rv20 uses spot_adj.  For moneyness use fwd_* / s_pcp_* (option-consistent), not spot_raw.
  9. Lots: `lot` = repaired lot of (contract, date).  2024+ = official NewBrdLotQty; 2021-23 = per-day GCD
     of OI, repaired (thin days, gcd mixing across lot revisions, neighbour rule).  P&L is per UNIT, so a
     lot error only changes size granularity.  Mid-life lot REVISIONS (e.g. SBIN 1500 -> 750 on
     2024-04-26) are listed in contracts().lot_revisions and do not skip positions.
 10. Corporate actions (stocks): a contract is re-struck by splits, bonuses, rights, demerger re-issues
     and dividend adjustments.  Detected per contract and date by (i) CHG_IN_OI == OI while the contract
     carried OI the day before (NSE re-issues adjusted contracts), (ii) >= 50% of OI moving to never-seen
     strikes while >= 50% of yesterday's OI vanishes, (iii) a > 3% step in raw/adjusted spot.  Lot changes
     on those dates are part of the CA.  contracts(sym).ca_dates; chain column `ca` = any CA in the life.
     simulate() rejects ('corporate_action') a position whose contract has a CA date in [entry, last
     day it could be held].  Ex-dates are announced weeks ahead, so this is treated as known at entry.
 11. Screens (per row): noarb (static bounds on the forward, monotone, vertical, convexity; tolerance
     max(Rs0.10, 5e-5 x spot) + 5% of price, greedy removal), pcp_ok (|parity residual| <= 1%), has_pair,
     in_range (a traded row's settle within [low, high] +/- 1 tick; otherwise the settle is NSE's
     theoretical price), stale (untraded, settle unchanged, > 2 ticks), iv_ok / iv_ref (IV within the smile
     of parity-clean strikes).  mark = noarb & not stale & (pcp_ok | no pair & (iv_ok | no reference)).
     trade = noarb & pcp_ok & vol > 0 & OI > 0 & in_range (bmc-strict).  trade_loose = same but an
     unpaired strike may pass on iv_ok.  entry_screen "auto" = trade for indices, trade_loose for stocks
     (liquid OTM stock legs often have no quoted ITM twin).  Liquidity thresholds (vol >= 50 index /
     25 stock lots, OI >= 50 lots) are applied by simulate()/tradable_rows(), not stored.
 12. EOD only: profit-take / stop checked at the CLOSE from the day after entry, never on the entry day;
     a day on which any leg lacks a clean mark is skipped (missing_marks).  Scheduled exits (time /
     forced / window end) wait for clean marks (next clean day); at the last session before a stock
     expiry the exit uses whatever exists ('forced_unclean').
 13. Stocks are physically settled: exit at the first session with <= 4 sessions to expiry (Thursday
     expiry -> the Friday before; Tuesday -> the Wednesday before); entries already inside that window are
     rejected.  Indices: hold to expiry -> FSP intrinsic, no exit order, exercise STT on long ITM legs.
 14. Margin per unit = worst-side width (max expiry loss of the legs, credit NOT netted) + exposure per
     short leg (index 2%, stock 3.5% of PCP-spot notional) + debit paid; index positions that may be held
     into an expiry day on/after 2024-11-20 reserve +2% per short leg for their whole life.
 15. Only SAME-EXPIRY, DEFINED-RISK structures: net short calls -> rejected; max loss must be > 0.
 16. Slippage per leg per fill: index max(1% of premium, Rs0.05), stock max(3%, Rs0.10); rules
     slip_mult = 2 doubles both.  Charges per order: gamma_lab.costs.option_charges dated schedule
     (STT / exchange / SEBI / stamp / GST, Rs20 brokerage) + 0.15% option-sale STT from 2026-04-01;
     exercise STT 0.125% (0.15% from 2026-04-01, as round 3).
 17. Memory: load ONE chain at a time (simulate_universe does).  NIFTY chain ~1.4M rows.  Never run two
     heavy processes at once.

API
  calendar   sessions() -> np.array;  n_sessions(d, e) (scalar/array);  shift_session(d, k);
             trading_T(d, e) = max(n_sessions, 1) / 252;  calendar_T(d, e);  data_dates(start, end)
  pricing    ndtr(x); b76_price(F, K, Tv, sigma, disc, is_call); b76_delta(F, K, Tv, sigma, is_call);
             b76_vega(F, K, Tv, sigma, disc); b76_iv(price, F, K, Tv, disc, is_call, lo=1e-4, hi=10) -> NaN
             outside the no-arbitrage band; bs_iv_spot(price, S, K, T, r, is_call)
  costs      slip_fill(px, 'BUY'|'SELL', kind='stock'|'index', mult=1); order_charges(price, units, d, side);
             exercise_stt(intrinsic, units, d); trade_charges(sim, units)
  data       clean_chain(sym, profile='kit', use_cache=True, columns=None) -> DataFrame (CHAIN_COLUMNS);
             build_chain(sym, profile) -> (chain, meta) [profile 'round3' = exact bmc_lib conventions];
             chain_meta(sym); contracts(sym) -> [e, first, last, monthly, redated_from, fsp, ca_dates,
             ca_kind, lot_revisions]; load_features(sym) -> DataFrame (FEATURE_COLUMNS); all_symbols();
             atm_iv(chain, pairs); panel_close(sym); adj_close_series(sym); ca_events_table()
             rescreen(chain, pcp_tol) -> chain with mark/trade/trade_loose recomputed at another parity tolerance
  universe   liquid_universe(date, n=50, lookback=60, min_days=40, include_indices=False) ->
             [symbol, turnover60, days, rank, sector] from sessions strictly before date;
             sector_map() -> {symbol: sector} (config.SECTOR_MAP via ast + renames + 9-name supplement);
             turnover_panel()
  quotes     ch = Chain(sym) | Chain(sym, chain, meta);  ch.dates, ch.monthly, ch.fsp, ch.spot;
             ch.day(d, e) -> rows; ch.quote(d, e, K, o) -> dict; ch.mark(d, e, K, o) -> clean mark or None;
             ch.front(d, strict=True); ch.next_monthly(d); ch.settlement(e, d); ch.ca_dates(e)
             tradable_rows(day, kind, screen, min_vol, min_oi_lots); pick_strike(day, o, target_strike=None,
             target_delta=None, kind, screen, beyond=None, direction=0)
  simulate   simulate(ch, candidates, rules=None) -> list of dicts (per UNIT of the structure).
             candidate = {entry_date, legs: [(expiry, strike, 'CE'|'PE', +1 long / -1 short[, qty])],
                          priority (lower = first), group, tag, meta: {...} -> trade columns, lots (for
                          sizing='fixed'), optional pt / stop_mult / time_exit overrides}
             rules (DEFAULT_RULES): pt (P&L >= pt x max profit; credit structures: x credit), stop_mult
             (loss >= stop_mult x credit; debit: x debit), time_exit (sessions to expiry), forced_exit=4,
             slip_mult=1, min_vol=None (50/25), min_oi_lots=50, entry_screen='auto', end_date (window end:
             close at that day's marks), require_credit, expiry_day_addon=True, margin_spot='pcp', skip_ca.
             result keys: ok, reason, symbol, entry_date, exit_date, exit_reason (pt / stop / time / forced
             / expiry / end / *_unclean), expiry, legs (entry/exit px and fills), lot, credit, exit_cost,
             gross_unit, max_loss_unit, margin_unit, width_unit, path_d / path_v (daily MTM per unit), ...
             simulate_universe(symbols, make_candidates(ch, features) -> candidates, rules) loops one
             symbol at a time.
  portfolio  allocate(sims, start=None, end=None, capital=2e5, margin_cap=1.8e5, max_loss_cap=1.5e4,
             sizing='max_loss'|'round3'|'fixed'|callable, risk_budget=None, one_per_underlying=True,
             sector_cap=None, sectors=None, max_per_group=None, max_open=None, no_entry_on_last_day=True,
             calendar=None) -> (trades, daily, skip_log).  Exits release margin before entries; lots =
             floor(budget / max_loss_per_lot) then cut to the free margin; skip if 0.
             trades: symbol, sector, entry_date, exit_date, expiry, exit_reason, legs ('SP950@20.00;...'),
             lots, lot, units, credit, exit_cost, gross, charges, net, max_loss, margin, width, dte_entry,
             nsess_entry, spot_entry, checks, missing_marks, priority, group, tag + candidate meta.
             daily: date, realized, unrealized, equity (= capital + P&L), margin, n_open.
  report     report(trades, daily) -> {yearly, monthly_last3y, stats{IS, OOS, ALL}};
             stats(trades, daily, d_from, d_to) (trades ENTERED in the window: trades, wins, win_pct, pf,
             net, pct_per_year, max_dd (daily MTM), worst_month_realized, worst_month_mtm, positive_months,
             trades_per_year, top3_share, profitable_years, exit_reasons, ...); yearly(trades, daily);
             monthly_last3y(trades, '2023-11', '2026-09'); split_stats; spearman(a, b); max_drawdown.
  Run IS and OOS as SEPARATE simulations (rules end_date = window end) so no position straddles the split.
"""
from __future__ import annotations

import ast
import gc
import glob
import json
import math
import os
import sys
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------------------- paths
KIT_VERSION = "r5kit-1.0"
KIT_DIR = os.path.dirname(os.path.abspath(__file__))
SS = os.path.abspath(os.path.join(KIT_DIR, "..", "..", ".."))          # swing_screener/
if SS not in sys.path:
    sys.path.insert(0, SS)
from gamma_lab import costs as gl_costs                                   # noqa: E402

_p = os.path.expanduser("~/gamma_lab_data/parquet")
PARQUET = _p if os.path.isdir(_p) else "/root/Bismoy_new/bismoy/gamma_lab_data/parquet"
BYSYM = os.path.join(PARQUET, "by_symbol")
PANEL = os.path.join(PARQUET, "underlying_panel.parquet")
ADJ_CLOSE = os.path.join(SS, "research_lab", "momentum_enhance", "adj_close.parquet")
CA_EVENTS_CSV = os.path.join(SS, "research_lab", "momentum_enhance", "ca_events.csv")
GLITCHES_CSV = os.path.join(SS, "research_lab", "momentum_enhance", "glitches.csv")
YAHOO = os.path.join(SS, "research_lab", "round3", "yahoo_daily.pkl")
CONFIG_PY = os.path.join(SS, "config.py")
FEAT_DIR = os.path.join(KIT_DIR, "features")
CHAIN_DIR = os.path.join(KIT_DIR, "chains")
SESSIONS_CACHE = os.path.join(FEAT_DIR, "_sessions.json")
TURNOVER_CACHE = os.path.join(FEAT_DIR, "_turnover_panel.parquet")

# --------------------------------------------------------------------------------------- constants
INDICES = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY")
SKIP_SYMBOLS = ("NIFTYFPI", "NIFTYNXT50")          # thin index files: no features built
IS_RANGE = ("2021-01-01", "2023-12-31")
OOS_RANGE = ("2024-01-01", "2026-09-18")
DATA_START, DATA_END = "2021-01-01", "2026-09-18"
RATE = 0.065
TD = 252
RV_N = 20
TICK = 0.05
CAPITAL = 200_000.0
MARGIN_CAP = 180_000.0
MAX_LOSS_CAP = 15_000.0
SLIP = {"index": (0.01, 0.05), "stock": (0.03, 0.10)}       # (fraction of premium, rupee floor) per fill
MIN_VOL = {"index": 50.0, "stock": 25.0}                    # entry-leg volume (lots) on the entry day
MIN_OI_LOTS = 50.0                                          # entry-leg open interest (lots) on the entry day
EXPOSURE = {"index": 0.02, "stock": 0.035}                  # exposure margin per short leg, x notional
EXPIRY_DAY_ADDON = 0.02                                     # index short legs on expiry day ...
EXPIRY_DAY_ADDON_FROM = "2024-11-20"                        # ... from this date (SEBI)
STOCK_FORCED_EXIT = 4                                       # stocks: out no later than 4 sessions pre-expiry
BROKERAGE = 20.0
GST = 0.18
STT_SELL_2026 = ("2026-04-01", 0.0015)                      # conservative Budget-2026 option-sale STT
EXERCISE_STT = [("1900-01-01", 0.00125), ("2026-04-01", 0.0015)]   # as round 3 (0.15% from 2026-04)

PROFILES = {
    # generalised screens (stocks + indices)
    "kit": dict(clock="trading", bounds="forward", arb_abs=None, arb_rel=0.05, lb_tol=0.003,
                pcp_tol=0.01, in_range=True, stale=True, lots="kit", smile=True),
    # bmc_lib.py exactly: spot-based static bounds, 1-point pair tolerance, calendar-day IV clock,
    # BS-on-spot IV, bmc lot rule, no traded-range / stale filters
    "round3": dict(clock="calendar", bounds="spot", arb_abs=1.0, arb_rel=0.05, lb_tol=0.003,
                   pcp_tol=0.01, in_range=False, stale=False, lots="round3", smile=False),
}

# verified 1:1 symbol continuations (old -> new), copied from research_lab/momentum_enhance/prep_data.py
RENAMES = [
    ("CADILAHC", "ZYDUSLIFE"), ("MOTHERSUMI", "MOTHERSON"), ("LTI", "LTIM"),
    ("LTIM", "LTM"), ("SRTRANSFIN", "SHRIRAMFIN"), ("PVR", "PVRINOX"),
    ("L&TFH", "LTF"), ("MCDOWELL-N", "UNITDSPR"), ("GMRINFRA", "GMRAIRPORT"),
    ("ZOMATO", "ETERNAL"), ("TATAMOTORS", "TMPV"),
]
# hand-assigned sectors for delisted / merged F&O names absent from config.SECTOR_MAP (kit supplement)
SECTOR_SUPPLEMENT = {
    "AMARAJABAT": "Auto-Ancillary", "DELTACORP": "Hospitality", "GSPL": "Oil-Gas",
    "GUJGASLTD": "Oil-Gas", "HDFC": "NBFC", "IBULHSGFIN": "NBFC", "IDFC": "NBFC",
    "MINDTREE": "IT", "PEL": "NBFC",
}
# NSE holidays used only to PROJECT sessions after the last Yahoo date (copied from paper_scheduler.py)
PROJECTED_HOLIDAYS = {"2026-11-05", "2026-12-25", "2027-01-26", "2027-03-22", "2027-04-02",
                      "2027-04-14", "2027-05-01", "2027-06-29", "2027-08-25", "2027-10-22",
                      "2027-11-05", "2027-11-11", "2027-11-12", "2027-12-25"}


def is_index(symbol):
    return symbol in INDICES or symbol in SKIP_SYMBOLS


def kind_of(symbol):
    return "index" if is_index(symbol) else "stock"


def iso(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def dte(a, b):
    """calendar days from a to b (ISO strings)"""
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# ======================================================================================= calendar
_SESS = None


SESSIONS_PROJECT_TO = date(2031, 12, 31)


def sessions(rebuild=False):
    """Sorted np.array of ISO session dates: option-data dates U Yahoo NIFTY dates (adds 2021-03-30,
    missing from the bhavcopy set, and the 2025-02-01 Budget Saturday) through the last Yahoo date
    (2026-11-04), then PROJECTED weekdays minus PROJECTED_HOLIDAYS (known to 2027) to 2031-12-31
    (long-dated index contracts).  Cached in features/_sessions.json."""
    global _SESS
    if _SESS is not None and not rebuild:
        return _SESS
    if os.path.exists(SESSIONS_CACHE) and not rebuild:
        with open(SESSIONS_CACHE) as fh:
            js = json.load(fh)
        if js.get("project_to") == SESSIONS_PROJECT_TO.isoformat():
            _SESS = np.array(js["sessions"])
            return _SESS
    u = pd.read_parquet(PANEL, columns=["trade_date"])
    s = set(u["trade_date"].unique())
    y = pd.read_pickle(YAHOO)["nifty"]
    yd = [d for d in y.index.strftime("%Y-%m-%d") if d >= DATA_START]
    s |= set(yd)
    last = max(s)
    d = date.fromisoformat(last) + timedelta(days=1)
    while d <= SESSIONS_PROJECT_TO:
        di = d.isoformat()
        if d.weekday() < 5 and di not in PROJECTED_HOLIDAYS:
            s.add(di)
        d += timedelta(days=1)
    _SESS = np.array(sorted(s))
    os.makedirs(FEAT_DIR, exist_ok=True)
    with open(SESSIONS_CACHE, "w") as fh:
        json.dump({"ai_assisted": True, "note": "panel dates U yahoo NIFTY dates, then projected weekdays",
                   "last_real": last, "project_to": SESSIONS_PROJECT_TO.isoformat(), "sessions": list(_SESS)}, fh)
    return _SESS


def _u10(x):
    return np.asarray(x).astype("U10")


def n_sessions(d, e):
    """Trading sessions t with d < t <= e (scalar or array of ISO strings)."""
    S = sessions()
    return np.searchsorted(S, _u10(e), side="right") - np.searchsorted(S, _u10(d), side="right")


def shift_session(d, k):
    """The session k steps after d (k < 0: before). d need not be a session."""
    S = sessions()
    i = int(np.searchsorted(S, d, side="right")) - 1          # last session <= d
    j = i + int(k)
    if j < 0 or j >= len(S):
        return None
    return str(S[j])


def trading_T(d, e):
    """volatility clock in years: max(n_sessions, 1) / 252"""
    return np.maximum(n_sessions(d, e), 1) / float(TD)


def calendar_T(d, e):
    return max(dte(d, e), 1) / 365.0


# ======================================================================================= pricing
# Standard normal CDF via the Cephes ndtr/erfc rational approximations (double precision).
_CP = np.array([2.46196981473530512524E-10, 5.64189564831068821977E-1, 7.46321056442269912687E0,
                4.86371970985681366614E1, 1.96520832956077098242E2, 5.26445194995477358631E2,
                9.34528527171957607540E2, 1.02755188689515710272E3, 5.57535335369399327526E2])
_CQ = np.array([1.0, 1.32281951154744992508E1, 8.67072140885989742329E1, 3.54937778887819891062E2,
                9.75708501743205489753E2, 1.82390916687909736289E3, 2.24633760818710981792E3,
                1.65666309194161350182E3, 5.57535340817727675546E2])
_CR = np.array([5.64189583547755073984E-1, 1.27536670759978104416E0, 5.01905042251180477414E0,
                6.16021097993053585195E0, 7.40974269950448939160E0, 2.97886665372100240670E0])
_CS = np.array([1.0, 2.26052863220117276590E0, 9.39603524938001434673E0, 1.20489539808096656605E1,
                1.70814450747565897222E1, 9.60896809063285878198E0, 3.36907645100081516050E0])
_CT = np.array([9.60497373987051638749E0, 9.00260197203842689217E1, 2.23200534594684319226E3,
                7.00332514112805075473E3, 5.55923013010394962768E4])
_CU = np.array([1.0, 3.35617141647503099647E1, 5.21357949780152679795E2, 4.59432382970980127987E3,
                2.26290000613890934246E4, 4.92673942608635921086E4])
_SQRT2 = math.sqrt(2.0)
_INV_SQRT2PI = 1.0 / math.sqrt(2.0 * math.pi)


def _polevl(x, coef):
    r = np.full_like(x, coef[0])
    for c in coef[1:]:
        r = r * x + c
    return r


def erfc(x):
    """complementary error function, vectorised (Cephes)."""
    x = np.asarray(x, dtype=float)
    ax = np.abs(x)
    small = ax < 1.0
    xs = np.where(small, x, 0.0)
    z = xs * xs
    out_small = 1.0 - xs * _polevl(z, _CT) / _polevl(z, _CU)
    al = np.where(small, 1.0, ax)
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        e = np.exp(-al * al)
        p = np.where(al < 8.0, _polevl(al, _CP) / _polevl(al, _CQ), _polevl(al, _CR) / _polevl(al, _CS))
    yl = e * p
    out_large = np.where(x < 0, 2.0 - yl, yl)
    return np.where(small, out_small, out_large)


def ndtr(x):
    """standard normal CDF"""
    return 0.5 * erfc(-np.asarray(x, dtype=float) / _SQRT2)


def npdf(x):
    x = np.asarray(x, dtype=float)
    return _INV_SQRT2PI * np.exp(-0.5 * x * x)


def _bcast(*a):
    return np.broadcast_arrays(*[np.asarray(v, dtype=float) for v in a])


def b76_price(F, K, Tv, sigma, disc, is_call):
    """Black-76 price. F forward, K strike, Tv volatility time (years), sigma vol, disc discount factor,
    is_call bool array. Vectorised; sigma*sqrt(Tv) == 0 -> discounted intrinsic."""
    F, K, Tv, sigma, disc = _bcast(F, K, Tv, sigma, disc)
    is_call = np.broadcast_to(np.asarray(is_call, dtype=bool), F.shape)
    sq = sigma * np.sqrt(np.maximum(Tv, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(F / K) + 0.5 * sq * sq) / sq
        d2 = d1 - sq
        call = disc * (F * ndtr(d1) - K * ndtr(d2))
        put = disc * (K * ndtr(-d2) - F * ndtr(-d1))
    px = np.where(is_call, call, put)
    intr = disc * np.where(is_call, np.maximum(F - K, 0.0), np.maximum(K - F, 0.0))
    return np.where(sq > 0, px, intr)


def b76_delta(F, K, Tv, sigma, is_call):
    """forward (undiscounted) delta: N(d1) for calls, N(d1)-1 for puts."""
    F, K, Tv, sigma = _bcast(F, K, Tv, sigma)
    is_call = np.broadcast_to(np.asarray(is_call, dtype=bool), F.shape)
    sq = sigma * np.sqrt(np.maximum(Tv, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(F / K) + 0.5 * sq * sq) / sq
    n1 = ndtr(d1)
    return np.where(is_call, n1, n1 - 1.0)


def b76_vega(F, K, Tv, sigma, disc):
    F, K, Tv, sigma, disc = _bcast(F, K, Tv, sigma, disc)
    sq = sigma * np.sqrt(np.maximum(Tv, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(F / K) + 0.5 * sq * sq) / sq
    return disc * F * npdf(d1) * np.sqrt(np.maximum(Tv, 0.0))


def b76_iv(price, F, K, Tv, disc, is_call, lo=1e-4, hi=10.0, rtol=1e-10, max_iter=100):
    """Implied Black-76 vol, vectorised safeguarded Newton (bisection fallback).
    The option is converted to its out-of-the-money equivalent through put-call parity (time value is
    identical), which keeps vega away from zero.  NaN where the price is not strictly inside the
    no-arbitrage band (discounted intrinsic, discounted F / K), or the vol is outside [lo, hi]."""
    price, F, K, Tv, disc = _bcast(price, F, K, Tv, disc)
    is_call = np.broadcast_to(np.asarray(is_call, dtype=bool), price.shape)
    out = np.full(price.shape, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        ok = (np.isfinite(price) & np.isfinite(F) & np.isfinite(K) & np.isfinite(Tv) & np.isfinite(disc)
              & (price > 0) & (F > 0) & (K > 0) & (Tv > 0) & (disc > 0))
    if not ok.any():
        return out
    idx = np.flatnonzero(ok.ravel())
    p = price.ravel()[idx]
    f = F.ravel()[idx]
    k = K.ravel()[idx]
    t = Tv.ravel()[idx]
    dc = disc.ravel()[idx]
    cl = is_call.ravel()[idx]
    intr = dc * np.where(cl, np.maximum(f - k, 0.0), np.maximum(k - f, 0.0))
    tv = p - intr                                   # time value = price of the OTM-equivalent option
    otm_call = k >= f
    upper = np.where(otm_call, dc * f, dc * k)
    good = (tv > 1e-12 * f) & (tv < upper)
    sl = np.full(len(p), lo)
    sh = np.full(len(p), hi)
    p_lo = b76_price(f, k, t, sl, dc, otm_call)
    p_hi = b76_price(f, k, t, sh, dc, otm_call)
    good &= (tv > p_lo) & (tv < p_hi)
    x = np.abs(np.log(f / k))
    sig = np.sqrt(np.maximum(2.0 * x / t, 0.0))
    bsg = np.sqrt(2.0 * math.pi / t) * tv / (dc * f)            # Brenner-Subrahmanyam
    sig = np.clip(np.maximum(sig, bsg), lo * 1.0001, hi * 0.9999)
    act = good.copy()
    for _ in range(max_iter):
        if not act.any():
            break
        a = np.flatnonzero(act)
        pv = b76_price(f[a], k[a], t[a], sig[a], dc[a], otm_call[a])
        fx = pv - tv[a]
        conv = np.abs(fx) <= rtol * tv[a]
        hi_mask = fx > 0
        sh[a] = np.where(hi_mask, sig[a], sh[a])
        sl[a] = np.where(hi_mask, sl[a], sig[a])
        vg = b76_vega(f[a], k[a], t[a], sig[a], dc[a])
        with np.errstate(divide="ignore", invalid="ignore"):
            nw = sig[a] - fx / vg
        bad = ~np.isfinite(nw) | (nw <= sl[a]) | (nw >= sh[a])
        nw = np.where(bad, 0.5 * (sl[a] + sh[a]), nw)
        narrow = (sh[a] - sl[a]) <= 1e-15 * np.maximum(sig[a], 1e-8)
        done = conv | narrow
        sig[a] = np.where(done, sig[a], nw)
        act[a[done]] = False
    res = np.where(good, sig, np.nan)
    flat = out.ravel()
    flat[idx] = res
    return flat.reshape(out.shape)


def bs_iv_spot(price, S, K, T, r, is_call, **kw):
    """Black-Scholes IV on SPOT with continuous rate r (bmc_lib / options_chain convention):
    identical to Black-76 with F = S e^{rT}, disc = e^{-rT}, Tv = T."""
    S, T = _bcast(S, T)
    return b76_iv(price, S * np.exp(r * T), K, T, np.exp(-r * T), is_call, **kw)


# ======================================================================================= costs
def slip_fill(px, side, kind="stock", mult=1.0):
    """Adverse fill of ONE leg order at settle px: BUY px + s, SELL max(px - s, 0) with
    s = max(pct x px, floor) x mult; (pct, floor) = SLIP[kind] (index 1%/Rs0.05, stock 3%/Rs0.10).
    mult = 2 is the '2x slippage' sensitivity (doubles both the % and the floor)."""
    pct, floor = SLIP[kind]
    s = max(px * pct, floor) * mult
    return px + s if side == "BUY" else max(px - s, 0.0)


def order_charges(price, units, d, side):
    """All-in charges (Rs) of ONE executed option order: price per unit, units = lots x lot, d ISO
    date, side BUY/SELL.  gamma_lab.costs.option_charges (dated STT / exchange / SEBI / stamp / GST
    schedule, Rs20 brokerage per order) evaluated for a single order, plus the conservative
    0.15% option-sale STT from 2026-04-01 (gamma_lab lists 0.10%)."""
    side = side.upper()
    c = gl_costs.option_charges(max(float(price), 0.0), 0.0, int(units), d, d, side)["total"]
    c -= BROKERAGE * (1.0 + GST)                      # option_charges books two orders; one here
    if side == "SELL" and d >= STT_SELL_2026[0]:
        c += (STT_SELL_2026[1] - gl_costs.rates_for(d)["stt_sell"]) * max(float(price), 0.0) * int(units)
    return float(c)


def exercise_stt(intrinsic, units, d):
    """STT on an exercised (in-the-money at expiry, cash-settled) LONG index option, on intrinsic."""
    if intrinsic <= 0:
        return 0.0
    rate = EXERCISE_STT[0][1]
    for eff, r in EXERCISE_STT:
        if d >= eff:
            rate = r
    return float(rate * intrinsic * units)


# ======================================================================================= raw data
def _read_symbol(symbol):
    import pyarrow.parquet as pq
    cols = ["trade_date", "expiry", "strike", "option_type", "high", "low", "close", "settle",
            "volume_lots", "oi_shares", "oi_change_shares", "lot_size", "source"]
    t = pq.read_table(os.path.join(BYSYM, f"{symbol}.parquet"), columns=cols)
    df = t.to_pandas(strings_to_categorical=True)
    del t
    df = df[df["option_type"].isin(["CE", "PE"])]
    out = pd.DataFrame({
        "d": df["trade_date"].astype(str).values,
        "e_raw": df["expiry"].astype(str).values,
        "K": df["strike"].astype(float).values,
        "o": (df["option_type"] == "PE").astype(np.int8).values,
        "hi": df["high"].astype(float).values,
        "lo": df["low"].astype(float).values,
        "close": df["close"].astype(float).values,
        "X": df["settle"].astype(float).values,
        "V": df["volume_lots"].fillna(0.0).astype(float).values,
        "OI": df["oi_shares"].fillna(0.0).astype(float).values,
        "CHG": df["oi_change_shares"].fillna(0.0).astype(float).values,
        "lot_raw": df["lot_size"].astype(float).values,
        "src": (df["source"] == "udiff").astype(np.int8).values,
    })
    return out


_PANEL = None
_ADJ = None


def panel_close(symbol):
    """{date: (close, close_source)} from underlying_panel.parquet (raw, NOT split-adjusted;
    2021-23 values are put-call-parity reconstructions, 2024+ published)."""
    global _PANEL
    if _PANEL is None:
        u = pd.read_parquet(PANEL, columns=["trade_date", "symbol", "close", "close_source"])
        _PANEL = {s: g.drop_duplicates("trade_date").set_index("trade_date")[["close", "close_source"]]
                  for s, g in u.groupby("symbol")}
    return _PANEL.get(symbol)


def adj_close_series(symbol):
    """split/bonus/demerger-adjusted close (momentum_enhance/adj_close.parquet), following RENAMES:
    an old symbol reads the stitched new column on its own dates.  None for indices / unknown."""
    global _ADJ
    if is_index(symbol):
        return None
    if _ADJ is None:
        _ADJ = pd.read_parquet(ADJ_CLOSE)
        _ADJ.index = _ADJ.index.strftime("%Y-%m-%d")
    col = symbol
    seen = set()
    while col not in _ADJ.columns:
        nxt = dict(RENAMES).get(col)
        if nxt is None or nxt in seen:
            return None
        seen.add(nxt)
        col = nxt
    return _ADJ[col].dropna()


def ca_events_table():
    """momentum_enhance/ca_events.csv (61 splits/bonuses/rights/demergers 2021-26, renames applied)."""
    ev = pd.read_csv(CA_EVENTS_CSV)
    ev["ex_date"] = pd.to_datetime(ev["ex_date"]).dt.strftime("%Y-%m-%d")
    return ev


def glitch_days():
    g = pd.read_csv(GLITCHES_CSV)
    g["trade_date"] = pd.to_datetime(g["trade_date"]).dt.strftime("%Y-%m-%d")
    return set(zip(g["symbol"], g["trade_date"]))


# ======================================================================================= re-dating
def redate_map(first, last, data_end, trade_dates):
    """bmc_lib.redate_map verbatim: a label that stops trading before its expiry and is succeeded on
    the next trading day by a label within 7 days of it is merged into the successor."""
    nxt = {}
    td = sorted(trade_dates)
    pos = {d: i for i, d in enumerate(td)}
    exps = sorted(first)
    for e in exps:
        L = last[e]
        if L >= e or L >= data_end:
            continue
        i = pos.get(L)
        if i is None or i + 1 >= len(td):
            continue
        nd = td[i + 1]
        cands = [e2 for e2 in exps if e2 != e and abs(dte(e, e2)) <= 7
                 and first[e2] > L and first[e2] <= nd]
        if cands:
            nxt[e] = min(cands, key=lambda x: (first[x], abs(dte(e, x))))
    out = {}
    for e in nxt:
        f, seen = e, set()
        while f in nxt and f not in seen:
            seen.add(f)
            f = nxt[f]
        out[e] = f
    return out


def monthly_expiries(first):
    """bmc rule: per calendar month the (re-dated) label listed longest before its expiry."""
    bym = {}
    for e, f in first.items():
        key = (dte(f, e), e)
        ym = e[:7]
        if ym not in bym or key > bym[ym][0]:
            bym[ym] = (key, e)
    return sorted(v[1] for v in bym.values())


# ======================================================================================= no-arbitrage
def _violations(k, x, disc, sgn, abs_tol, rel_tol):
    """bmc_lib._violations with the pair/triple tolerance as parameters."""
    n = len(k)
    cnt = np.zeros(n)
    tot = 0
    if n >= 2:
        dk = np.diff(k)
        dx = np.diff(x)
        tol2 = abs_tol + rel_tol * np.maximum(x[:-1], x[1:])
        bad2 = (sgn * dx > tol2) | ((-sgn * dx - dk * disc) > tol2)
        cnt[:-1] += bad2
        cnt[1:] += bad2
        tot += int(bad2.sum())
    if n >= 3:
        w = (k[2:] - k[1:-1]) / (k[2:] - k[:-2])
        conv = (x[1:-1] - (w * x[:-2] + (1 - w) * x[2:])) > (abs_tol + rel_tol * x[1:-1])
        cnt[:-2] += conv
        cnt[1:-1] += conv
        cnt[2:] += conv
        tot += int(conv.sum())
    return cnt, tot


def _greedy_noarb(K, X, V, ok, disc, sgn, abs_tol, rel_tol):
    """bmc_lib.noarb_ok greedy removal (static bounds already applied in `ok`)."""
    ok = ok.copy()
    n = len(K)
    for _ in range(n):
        idx = np.flatnonzero(ok)
        if len(idx) < 2:
            break
        cnt, tot = _violations(K[idx], X[idx], disc, sgn, abs_tol, rel_tol)
        if tot == 0:
            break
        cand = np.flatnonzero(cnt == cnt.max())
        if len(cand) > 1:
            v = V[idx[cand]]
            cand = cand[v == v.min()]
        if len(cand) > 1:
            left = []
            for j in cand:
                keep = np.delete(idx, j)
                left.append(_violations(K[keep], X[keep], disc, sgn, abs_tol, rel_tol)[1])
            left = np.array(left)
            cand = cand[left == left.min()]
        ok[idx[cand[0]]] = False
    return ok


# ======================================================================================= chain build
def _contract_days(u):
    """per (e, d) aggregates used by lot repair and CA detection"""
    v = u[["e", "d", "lot_raw", "OI", "CHG", "src", "e_raw"]].assign(has_oi=(u["OI"] > 0).astype(np.int32))
    cd = v.groupby(["e", "d"], sort=True).agg(
        lot_rep=("lot_raw", "median"), n_oi=("has_oi", "sum"),
        oi=("OI", "sum"), chg=("CHG", "sum"), src=("src", "max"),
        e_raw=("e_raw", "first")).reset_index()
    return cd


def _detect_restrike(cd):
    """OI / CHG_IN_OI inconsistency: on a re-strike (split, bonus, rights, dividend adjustment,
    demerger re-issue) NSE reports every adjusted contract as new (change in OI == OI) while the
    contract carried OI the previous day.  incons = (OI_prev - (OI_t - CHG_t)) / OI_prev is ~0 on
    normal days and ~1 on re-strike days (scratch/explore_oichg.py).  cd must aggregate ALL
    pre-expiry rows: a strike closed to zero OI keeps its negative CHG row."""
    cd = cd.sort_values(["e", "d"]).copy()
    cd["oi_prev"] = cd.groupby("e")["oi"].shift(1)
    cd["d_prev"] = cd.groupby("e")["d"].shift(1)
    cd["e_raw_prev"] = cd.groupby("e")["e_raw"].shift(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        cd["incons"] = (cd["oi_prev"] - (cd["oi"] - cd["chg"])) / cd["oi_prev"]
    hit = (cd["incons"] >= 0.5) & (cd["oi_prev"] > 0) & (cd["e_raw"] == cd["e_raw_prev"])
    if hit.any():                       # CHG refers to the previous SESSION: skip gaps (2021-03-30 missing)
        h = cd[hit]
        adj = n_sessions(h["d_prev"].values, h["d"].values) == 1
        hit.loc[h.index[~adj]] = False
    return cd.loc[hit, ["e", "d", "incons"]]


def _detect_remap(v):
    """strike re-mapping: on day t >= 50% of the contract's OI sits on (type, strike) keys never seen
    before in its life AND >= 50% of the previous day's OI sat on keys absent on t.  `v` = ALL
    pre-expiry rows (a strike traded down to zero OI is still present, so it does not 'vanish')."""
    first = v.groupby(["e", "o", "K"])["d"].transform("min")
    tot = v.groupby(["e", "d"])["OI"].sum()
    newoi = v["OI"].where(v["d"] == first, 0.0).groupby([v["e"], v["d"]]).sum()
    cdays = tot.reset_index()[["e", "d"]].sort_values(["e", "d"])
    cdays["d_next"] = cdays.groupby("e")["d"].shift(-1)
    m = v.merge(cdays, on=["e", "d"], how="left")
    keys = v[["e", "d", "o", "K"]].rename(columns={"d": "d_next"}).assign(present=True)
    m = m.merge(keys, on=["e", "d_next", "o", "K"], how="left")
    van = m["OI"].where(m["present"].isna() & m["d_next"].notna(), 0.0)
    van = van.groupby([m["e"], m["d_next"]]).sum()
    van.index.names = ["e", "d"]
    totp = tot.groupby(level=0).shift(1)
    res = pd.DataFrame({"tot": tot, "new": newoi, "totp": totp}).join(van.rename("van"), how="left")
    res["van"] = res["van"].fillna(0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        hit = (res["new"] / res["tot"] >= 0.5) & (res["van"] / res["totp"] >= 0.5) & (res["totp"] > 0)
    out = res[hit].reset_index()[["e", "d"]]
    return out


def _spot_ratio_events(symbol, dates):
    """symbol-level CA dates where raw panel close / adjusted close changes by > 3% overnight
    (split, bonus, rights, demerger in adj_close).  Days touched by a known PCP glitch are ignored."""
    adj = adj_close_series(symbol)
    pc = panel_close(symbol)
    if adj is None or pc is None:
        return []
    raw = pc["close"]
    j = pd.concat([raw.rename("raw"), adj.rename("adj")], axis=1, join="inner").dropna()
    j = j[j.index.isin(dates)]
    if len(j) < 2:
        return []
    f = np.log(j["raw"] / j["adj"])
    jump = f.diff().abs()
    gl = glitch_days()
    out = []
    idx = list(j.index)
    for i in range(1, len(idx)):
        if jump.iloc[i] > 0.03:
            d, dp = idx[i], idx[i - 1]
            if (symbol, d) in gl or (symbol, dp) in gl:
                continue
            out.append((d, float(np.exp(-(f.iloc[i] - f.iloc[i - 1])))))   # k = adj-factor step
    return out


def _repair_lots_kit(cd, seg_breaks, first=None, index_mode=False):
    """Per (e, d) lot.  udiff (2024+) = reported NewBrdLotQty (official).  Legacy (2021-23) = per-day GCD
    of OI, which is a multiple of the lot on thin days and gcd(old, new) when positions opened under two
    lot sizes mix (VEDL 2022-11: 50 for lots 1550/2000).  Legacy days only, references = legacy days
    with >= 6 OI rows (a UDiFF value is used only within 7 calendar days):
      1. per contract and CA segment: one-day blips between agreeing reliable neighbours are removed;
         (stocks) values < 0.5 x the segment's reliable median are 'mixing' and take the NEXT reliable
         value (post-revision lot); thin days take the previous reliable value;
      2a. stocks: across contracts on the same day, a value < 0.5 x the largest reliable value of any
         live contract takes the value of the most recently listed reliable contract (current lot);
      2b. indices: a day consensus C = among the reliable contract values of the day, of two values in a
         divisor relation the one held by more contracts (ties: more recently listed); a contract-day
         value that properly divides C (gcd mixture) becomes C; a proper multiple of C becomes C only on
         thin days or runs <= 3 days.  Unrelated values (BANKNIFTY 25 vs 15 at the 2023 revision) stay.
    Returns a Series aligned with cd (cd sorted by e, d)."""
    lots = cd["lot_rep"].to_numpy(float).copy()
    src = cd["src"].to_numpy()
    n_oi = cd["n_oi"].to_numpy()
    e_arr = cd["e"].to_numpy()
    d_arr = cd["d"].to_numpy()
    dnum = np.array(d_arr, dtype="datetime64[D]").astype(np.int64)
    starts = np.flatnonzero(np.r_[True, e_arr[1:] != e_arr[:-1]])
    ends = np.r_[starts[1:], len(cd)]
    for s0, s1 in zip(starts, ends):
        e = e_arr[s0]
        brk = sorted(seg_breaks.get(e, []))
        cuts = sorted(set([s0] + [s0 + int(np.searchsorted(d_arr[s0:s1], b)) for b in brk] + [s1]))
        for a, b in zip(cuts[:-1], cuts[1:]):
            if b <= a:
                continue
            L = lots[a:b]
            leg = src[a:b] == 0
            if not leg.any():
                continue
            dn = dnum[a:b]
            rel = leg & (n_oi[a:b] >= 6) & np.isfinite(L)
            mixing = np.zeros(b - a, dtype=bool)
            if rel.any() and not index_mode:          # indices: gcd mixtures go to the day consensus (2b)
                med = np.median(L[rel])
                mixing = leg & (L < 0.5 * med)
                rel &= ~mixing
            ri = np.flatnonzero(rel)
            for q in range(1, len(ri) - 1):
                i, p_, n_ = ri[q], ri[q - 1], ri[q + 1]
                if L[i] != L[p_] and L[p_] == L[n_]:
                    L[i] = L[p_]
            ud = np.flatnonzero((~leg) & np.isfinite(L))
            for i in np.flatnonzero(~rel & leg):
                prv, nxt = ri[ri < i], ri[ri > i]
                if mixing[i]:
                    j = nxt[0] if len(nxt) else (prv[-1] if len(prv) else -1)
                else:
                    j = prv[-1] if len(prv) else (nxt[0] if len(nxt) else -1)
                if j < 0 and len(ud):
                    k = ud[np.argmin(np.abs(dn[ud] - dn[i]))]
                    if abs(dn[k] - dn[i]) <= 7:
                        j = k
                if j >= 0:
                    L[i] = L[j]
            lots[a:b] = L
    w = pd.DataFrame({"e": e_arr, "d": d_arr, "L": lots, "leg": src == 0, "rel": (src == 0) & (n_oi >= 6)})
    if first is None or not w["leg"].any():
        return pd.Series(lots, index=cd.index)
    w["first"] = w["e"].map(first)
    r = w[w["rel"] & np.isfinite(w["L"])]
    if not len(r):
        return pd.Series(lots, index=cd.index)
    if index_mode:
        # day consensus: among reliable values in a divisor relation keep the one held by more contracts
        # (ties -> the more recently listed); unrelated values (e.g. 25 vs 15 at a revision) both survive
        cons = {}
        for d, g in r.groupby("d"):
            cnt = g.groupby("L").size()
            newest = g.groupby("L")["first"].max()
            V = sorted(cnt.index)
            drop = set()
            for x in V:
                for y in V:
                    if x < y and abs(y % x) < 1e-9 and x not in drop and y not in drop:
                        loser = x if (cnt[x], newest[x]) < (cnt[y], newest[y]) else y
                        drop.add(loser)
            keep = [v for v in V if v not in drop]
            cons[d] = float(g[g["L"].isin(keep)].sort_values(["first", "e"])["L"].iloc[-1])
        C = w["d"].map(cons).values
        L0 = lots.copy()
        # run length of each value inside its contract (consecutive days with the same value)
        brk = np.r_[True, (e_arr[1:] != e_arr[:-1]) | (L0[1:] != L0[:-1])]
        rid = np.cumsum(brk)
        runlen = pd.Series(rid).map(pd.Series(rid).value_counts()).values
        with np.errstate(invalid="ignore", divide="ignore"):
            div = w["leg"].values & np.isfinite(C) & (L0 < C) & (np.abs(np.mod(C, L0)) < 1e-9)
            mul = w["leg"].values & np.isfinite(C) & (L0 > C) & (np.abs(np.mod(L0, C)) < 1e-9) & \
                ((runlen <= 3) | ~w["rel"].values)
        lots = np.where(div | mul, C, L0)
    else:
        mx = r.groupby("d")["L"].max()
        r = r.assign(mx=r["d"].map(mx))
        cand = r[r["L"] >= 0.5 * r["mx"]].sort_values(["d", "first"])
        cur = cand.groupby("d")["L"].last()
        wm = w["d"].map(mx)
        bad = w["leg"] & wm.notna() & (w["L"] < 0.5 * wm)
        if bad.any():
            lots = np.where(bad.values, w["d"].map(cur).values, lots)
    return pd.Series(lots, index=cd.index)


def _fix_neighbours(lot_e, monthly):
    """bmc lot rule: a monthly whose lot differs from BOTH neighbouring monthlies, which agree with each
    other, takes the neighbours' lot."""
    es = [e for e in monthly if e in lot_e]
    fix = {}
    for a, b, c in zip(es, es[1:], es[2:]):
        if lot_e[b] != lot_e[a] and lot_e[b] != lot_e[c] and lot_e[a] == lot_e[c]:
            fix[b] = float(lot_e[a])
    return fix


def _chunks_by_contract(counts, chunk_rows):
    """group contracts (e -> row count) into chunks of <= chunk_rows rows (a contract never splits)"""
    out, cur, n = [], [], 0
    for e, c in sorted(counts.items()):
        if cur and n + c > chunk_rows:
            out.append(cur)
            cur, n = [], 0
        cur.append(e)
        n += c
    if cur:
        out.append(cur)
    return out


def _clean_block(u, P, spot):
    """Screens + IV for a block of universe rows (complete (d, e) groups), sorted by (d, e, o, K).
    Returns a compact DataFrame in CHAIN_COLUMNS order (lot/ca filled by the caller)."""
    dv, ev = u["d"].values, u["e"].values
    chg_ = np.r_[False, (dv[1:] != dv[:-1]) | (ev[1:] != ev[:-1])]
    gi = np.cumsum(chg_)                                     # contiguous (d, e) group id
    starts = np.flatnonzero(np.r_[True, chg_[1:]])
    gd, ge = dv[starts], ev[starts]
    gdte = np.array([dte(a, b) for a, b in zip(gd, ge)], dtype=np.int64)
    gTc = np.maximum(gdte, 1) / 365.0
    gdisc = np.exp(-RATE * gTc)
    gns = n_sessions(gd, ge)
    gS = np.array([spot.get(x, np.nan) for x in gd], dtype=float)
    K = u["K"].values
    X = u["X"].values
    V = u["V"].values
    o = u["o"].values
    isc = o == 0
    # ---- put-call parity (bmc): S_imp = C - P + K disc; PCP spot = median S_imp over <= 5 strikes with
    #      the smallest |C - P| among strikes traded on both sides (all common strikes if < 3 such)
    c = pd.DataFrame({"g": gi[isc], "K": K[isc], "Xc": X[isc], "Vc": V[isc]})
    p = pd.DataFrame({"g": gi[~isc], "K": K[~isc], "Xp": X[~isc], "Vp": V[~isc]})
    pr = c.merge(p, on=["g", "K"])
    del c, p
    pr["simp"] = pr["Xc"].values - pr["Xp"].values + pr["K"].values * gdisc[pr["g"].values]
    pr["liq"] = (pr["Vc"].values > 0) & (pr["Vp"].values > 0)
    nliq = pr.groupby("g")["liq"].transform("sum").values
    el = pr.loc[pr["liq"].values | (nliq < 3), ["g", "K", "simp"]].copy()
    el["acp"] = np.abs(pr.loc[el.index, "Xc"].values - pr.loc[el.index, "Xp"].values)
    el = el.sort_values(["g", "acp", "K"], kind="mergesort")
    s_pcp_g = el.groupby("g").head(5).groupby("g")["simp"].median()
    del el
    gspcp = np.full(len(starts), np.nan)
    gspcp[s_pcp_g.index.values] = s_pcp_g.values
    gsref = np.where(np.isfinite(gspcp), gspcp, gS)
    gfwd = gsref / gdisc
    pr["dev"] = pr["simp"].values / gspcp[pr["g"].values] - 1.0
    # map parity deviation back to rows (both CE and PE of a common strike share it)
    pk = pd.MultiIndex.from_arrays([pr["g"].values, pr["K"].values])
    rk = pd.MultiIndex.from_arrays([gi, K])
    pos = pk.get_indexer(rk)
    has_pair = pos >= 0
    pcp_dev = np.where(has_pair, pr["dev"].values[np.maximum(pos, 0)], np.nan)
    del pr, pk, rk, pos
    with np.errstate(invalid="ignore"):
        pcp_ok = np.abs(pcp_dev) <= P["pcp_tol"]
    # ---- static bounds
    disc = gdisc[gi]
    if P["bounds"] == "spot":
        S = gS[gi]
        lb = np.where(isc, np.maximum(S - K * disc, 0.0), np.maximum(K * disc - S, 0.0)) - P["lb_tol"] * S
        ub = np.where(isc, S, K * disc)
        with np.errstate(invalid="ignore"):
            ok0 = (X >= lb) & (X <= ub + 1e-9) & np.isfinite(S)
        abs_tol = np.full(len(u), float(P["arb_abs"]))
    else:
        Sr = gsref[gi]
        F = gfwd[gi]
        lb = disc * np.where(isc, np.maximum(F - K, 0.0), np.maximum(K - F, 0.0)) - P["lb_tol"] * Sr
        ub = np.where(isc, disc * F, disc * K) + P["lb_tol"] * Sr
        with np.errstate(invalid="ignore"):
            ok0 = (X >= lb) & (X <= ub + 1e-9) & np.isfinite(Sr)
        abs_tol = (np.maximum(2 * TICK, 5e-5 * Sr) if P["arb_abs"] is None
                   else np.full(len(u), float(P["arb_abs"])))
    del lb, ub
    rel_tol = P["arb_rel"]
    sgn = np.where(isc, 1.0, -1.0)
    gdo = gi.astype(np.int64) * 2 + o
    idx = np.flatnonzero(ok0)
    viol = set()
    if len(idx) >= 2:
        gk, k_, x_, dc_, at_, sg_ = gdo[idx], K[idx], X[idx], disc[idx], abs_tol[idx], sgn[idx]
        same1 = gk[:-1] == gk[1:]
        dk = k_[1:] - k_[:-1]
        dx = x_[1:] - x_[:-1]
        tol2 = at_[:-1] + rel_tol * np.maximum(x_[:-1], x_[1:])
        with np.errstate(invalid="ignore"):
            bad2 = same1 & ((sg_[:-1] * dx > tol2) | ((-sg_[:-1] * dx - dk * dc_[:-1]) > tol2))
        viol |= set(gk[:-1][bad2].tolist())
        if len(idx) >= 3:
            same2 = same1[:-1] & same1[1:]
            with np.errstate(divide="ignore", invalid="ignore"):
                w = (k_[2:] - k_[1:-1]) / (k_[2:] - k_[:-2])
                conv = same2 & ((x_[1:-1] - (w * x_[:-2] + (1 - w) * x_[2:])) > (at_[1:-1] + rel_tol * x_[1:-1]))
            viol |= set(gk[1:-1][conv].tolist())
    noarb = ok0.copy()
    if viol:
        bnd = np.flatnonzero(np.r_[True, gdo[1:] != gdo[:-1]])
        bend = np.r_[bnd[1:], len(gdo)]
        start_of = dict(zip(gdo[bnd].tolist(), zip(bnd.tolist(), bend.tolist())))
        for gg in viol:
            s0, s1 = start_of[gg]
            noarb[s0:s1] = _greedy_noarb(K[s0:s1], X[s0:s1], V[s0:s1], ok0[s0:s1], float(disc[s0]),
                                         float(sgn[s0]), float(abs_tol[s0]), rel_tol)
    # ---- traded-range / stale (kit)
    if P["in_range"]:
        with np.errstate(invalid="ignore"):
            in_range = (V <= 0) | ((X >= u["lo"].values - TICK) & (X <= u["hi"].values + TICK))
    else:
        in_range = np.ones(len(u), dtype=bool)
    if P["stale"]:
        sv = pd.DataFrame({"e": ev, "o": o, "K": K, "d": dv, "X": X, "V": V})
        sv = sv.sort_values(["e", "o", "K", "d"], kind="mergesort")
        prevX = sv.groupby(["e", "o", "K"], sort=False)["X"].shift(1).values
        st = (sv["V"].values <= 0) & (sv["X"].values == prevX) & (sv["X"].values > 2 * TICK)
        stale = np.zeros(len(u), dtype=bool)
        stale[sv.index.values] = st
        del sv, prevX, st
    else:
        stale = np.zeros(len(u), dtype=bool)
    # ---- IV / delta
    if P["clock"] == "trading":
        Tv = np.maximum(gns[gi], 1) / float(TD)
        F = gfwd[gi]
        iv = b76_iv(X, F, K, Tv, disc, isc)
        delta = b76_delta(F, K, Tv, iv, isc)
    else:
        S = gS[gi]
        Tc = gTc[gi]
        iv = bs_iv_spot(X, S, K, Tc, RATE, isc, hi=5.0)
        delta = b76_delta(S * np.exp(RATE * Tc), K, Tc, iv, isc)
    # ---- IV-smile consistency (kit): an option is compared with the smile of the (d, e) strikes that
    #      pass parity + no-arb + traded-range (CE/PE IV averaged per strike, linear in log-moneyness).
    #      Inside the reference range: |iv - ref| <= max(5 vol pts, 25% of ref); outside (wings, flat
    #      extrapolation of the edge IV): 0.7 ref - 0.02 <= iv <= 2 ref + 0.05.  Needs >= 3 reference strikes.
    n_ = len(u)
    iv_ref = np.ones(n_, dtype=bool)
    iv_ok = np.ones(n_, dtype=bool)
    if P.get("smile"):
        iv_ref[:] = False
        iv_ok[:] = False
        Fr = gfwd[gi]
        with np.errstate(divide="ignore", invalid="ignore"):
            xr = np.log(K / Fr)
        refm = pcp_ok & noarb & in_range & np.isfinite(iv) & (iv > 0) & np.isfinite(xr)
        if refm.any():
            rdf = pd.DataFrame({"g": gi[refm], "x": xr[refm], "iv": iv[refm]}).groupby(["g", "x"])["iv"].mean().reset_index()
            rg, rx, rv = rdf["g"].values, rdf["x"].values, rdf["iv"].values
            rb = np.flatnonzero(np.r_[True, rg[1:] != rg[:-1]])
            rend = np.r_[rb[1:], len(rg)]
            gend = np.r_[starts[1:], n_]
            for a_, b_ in zip(rb, rend):
                if b_ - a_ < 3:
                    continue
                gg = rg[a_]
                s0, s1 = starts[gg], gend[gg]
                xi = xr[s0:s1]
                ref = np.interp(xi, rx[a_:b_], rv[a_:b_])
                inside = (xi >= rx[a_]) & (xi <= rx[b_ - 1])
                v = iv[s0:s1]
                with np.errstate(invalid="ignore"):
                    ok_in = np.abs(v - ref) <= np.maximum(0.05, 0.25 * ref)
                    ok_out = (v >= 0.7 * ref - 0.02) & (v <= 2.0 * ref + 0.05)
                iv_ref[s0:s1] = True
                iv_ok[s0:s1] = np.where(inside, ok_in, ok_out) & np.isfinite(v)
    pairok = pcp_ok | (~has_pair & (iv_ok | ~iv_ref))          # marks: unpaired + no reference -> bmc rule
    mark = noarb & pairok & ~stale
    base_tr = noarb & (V > 0) & (u["OI"].values > 0) & in_range
    loose_ok = pcp_ok | (~has_pair & iv_ok & iv_ref)
    out = pd.DataFrame({
        "d": dv, "e": ev, "e_raw": u["e_raw"].values, "K": K, "o": o.astype(np.int8), "settle": X,
        "close": u["close"].values.astype(np.float32), "high": u["hi"].values.astype(np.float32),
        "low": u["lo"].values.astype(np.float32), "vol": V.astype(np.float32),
        "oi_lots": np.zeros(len(u), dtype=np.float32), "lot": np.zeros(len(u), dtype=np.float32),
        "lot_raw": u["lot_raw"].values.astype(np.float32),
        "nsess": gns[gi].astype(np.int16), "dte": gdte[gi].astype(np.int16),
        "fwd": gfwd[gi], "s_pcp": gspcp[gi],
        "noarb": noarb, "pcp_ok": pcp_ok, "has_pair": has_pair, "pcp_dev": pcp_dev.astype(np.float32),
        "in_range": in_range, "stale": stale, "iv_ref": iv_ref, "iv_ok": iv_ok, "mark": mark,
        "trade": base_tr & pcp_ok, "trade_loose": base_tr & loose_ok,
        "iv": iv.astype(np.float32), "delta": delta.astype(np.float32),
        "monthly": np.zeros(len(u), dtype=bool), "ca": np.zeros(len(u), dtype=bool),
    })
    return out


def build_chain(symbol, profile="kit", verbose=False, chunk_rows=200_000):
    """Clean the full option chain of one underlying.  Returns (chain DataFrame, meta dict); see
    clean_chain() for the columns.  Phase A works on the whole symbol (re-dating, FSP, contract-day
    aggregates, corporate actions, lots, turnover); phase B cleans blocks of whole contracts
    (<= chunk_rows rows) to bound memory (NIFTY: ~1.4M rows)."""
    P = PROFILES[profile]
    t0 = time.time()
    kind = kind_of(symbol)
    raw = _read_symbol(symbol)
    dates = sorted(pd.unique(raw["d"]))
    data_end = dates[-1]
    g = raw.groupby("e_raw")["d"].agg(["min", "max"])
    rmap = redate_map(g["min"].to_dict(), g["max"].to_dict(), data_end, dates)
    raw["e"] = raw["e_raw"].map(lambda x: rmap.get(x, x)) if rmap else raw["e_raw"]
    first = raw.groupby("e")["d"].min().to_dict()
    last_trade = raw.groupby("e")["d"].max().to_dict()
    monthly = monthly_expiries(first)
    mset = set(monthly)
    # FSP: on its expiry day an expiring contract's settle column = underlying settlement price
    ex = raw[(raw["d"] == raw["e"]) & (raw["X"] > 0)]
    fsp = ex.groupby("e")["X"].median().to_dict()
    ex_oi = ex[ex["OI"] > 0].sort_values("OI", kind="mergesort").drop_duplicates(
        ["d", "e", "o", "K"], keep="last")[["e", "lot_raw"]]
    del ex
    # traded rows for turnover (expiring rows on expiry day: premium = close)
    tr = raw.loc[raw["V"] > 0, ["d", "e", "V", "X", "close", "lot_raw"]].copy()
    tr["prem"] = np.where(tr["d"].values == tr["e"].values, tr["close"].values, tr["X"].values)
    tr = tr[["d", "e", "V", "prem", "lot_raw"]]
    # pre-expiry rows; duplicates only possible among re-dated labels -> de-duplicate those (higher OI)
    pre = raw[raw["d"] < raw["e"]]
    del raw
    gc.collect()
    if rmap:
        aff = pre["e"].isin(set(rmap.values()))
        if aff.any():
            a = pre[aff].sort_values("OI", kind="mergesort").drop_duplicates(["d", "e", "o", "K"], keep="last")
            pre = pd.concat([pre[~aff], a])
    pre = pre.reset_index(drop=True)
    univ = (pre["X"].values > 0) & (pre["OI"].values > 0)

    # ---- spot
    pc = panel_close(symbol)
    spot = pc["close"].to_dict() if pc is not None else {}
    spot_src = pc["close_source"].to_dict() if pc is not None else {}

    # ---- contract-day aggregates (stocks: all pre-expiry rows, so closed-out strikes keep their CHG)
    cd = _contract_days(pre if kind == "stock" else pre[univ])

    # ---- corporate actions (stocks only)
    ca = {e: [] for e in first}
    ca_kind = {}
    sym_events = []
    if kind == "stock":
        rs = _detect_restrike(cd)
        rm = _detect_remap(pre[["e", "d", "o", "K", "OI"]])
        for e, d in zip(rs["e"], rs["d"]):
            ca[e].append(d)
            ca_kind.setdefault((e, d), set()).add("restrike")
        for e, d in zip(rm["e"], rm["d"]):
            ca[e].append(d)
            ca_kind.setdefault((e, d), set()).add("remap")
        sym_events = _spot_ratio_events(symbol, set(dates))
        for d, k in sym_events:
            for e in first:
                if first[e] < d <= e:
                    ca[e].append(d)
                    ca_kind.setdefault((e, d), set()).add("spot_ratio")
    ca = {e: sorted(set(v)) for e, v in ca.items()}

    # ---- lots
    lot_rev = {e: [] for e in first}
    if P["lots"] == "kit":
        cd["lot"] = _repair_lots_kit(cd, ca, first, index_mode=(kind == "index"))
        lot_e = cd.groupby("e")["lot"].median().to_dict()
        nofix = {e for e in ca if ca[e]}
        fix = {} if kind == "index" else \
            {e: v for e, v in _fix_neighbours(lot_e, monthly).items() if e not in nofix}
        if fix:
            m = cd["e"].isin(list(fix)) & (cd["src"] == 0)
            cd.loc[m, "lot"] = cd.loc[m, "e"].map(fix)
        cds = cd.sort_values(["e", "d"])
        prevlot = cds.groupby("e")["lot"].shift(1)
        chg_rows = cds[(prevlot.notna()) & (cds["lot"] != prevlot)]
        for e, d, l0, l1 in zip(chg_rows["e"], chg_rows["d"], prevlot[chg_rows.index], chg_rows["lot"]):
            if d in ca.get(e, []):
                ca_kind.setdefault((e, d), set()).add("lot_change")
            else:
                lot_rev[e].append((d, float(l0), float(l1)))
        lot_of = dict(zip(zip(cd["e"].values, cd["d"].values), cd["lot"].values))
        round3_fix = None
    else:
        mon = np.array(monthly)
        jj = np.searchsorted(mon, np.array(dates), side="left")
        front_ge = {d: (mon[k] if k < len(mon) else None) for d, k in zip(dates, jj)}
        fu = pre.loc[univ, ["d", "e", "lot_raw"]]
        fr = fu[fu["e"].values == np.array([front_ge[x] for x in fu["d"].values], dtype=object)]
        exd = ex_oi[ex_oi["e"].isin(mset)]
        lv = pd.concat([fr[["e", "lot_raw"]], exd[["e", "lot_raw"]]])
        round3_fix = _fix_neighbours(lv.groupby("e")["lot_raw"].median().to_dict(), monthly)
        lot_of = None
        del fu, fr, lv
    del cd

    # ---- phase B: clean blocks of whole contracts
    u_all = pre.loc[univ, ["d", "e", "e_raw", "K", "o", "hi", "lo", "close", "X", "V", "OI", "lot_raw"]]
    del pre
    gc.collect()
    counts = u_all.groupby("e").size().to_dict()
    parts = []
    for es in _chunks_by_contract(counts, chunk_rows):
        u = u_all[u_all["e"].isin(es)].sort_values(["d", "e", "o", "K"], kind="mergesort").reset_index(drop=True)
        blk = _clean_block(u, P, spot)
        if lot_of is not None:
            lots = np.array([lot_of.get((e, d), np.nan) for e, d in zip(blk["e"].values, blk["d"].values)])
            lots = np.where(np.isfinite(lots), lots, blk["lot_raw"].values)
        else:
            lots = np.array([round3_fix.get(e, l_) for e, l_ in zip(blk["e"].values, blk["lot_raw"].values)])
        blk["lot"] = lots.astype(np.float32)
        blk["oi_lots"] = (u["OI"].values / lots).astype(np.float32)
        blk["monthly"] = blk["e"].isin(mset).values
        blk["ca"] = np.array([bool(ca.get(e)) for e in blk["e"].values])
        # contract-major order inside the file: (e, d, o, K)
        parts.append(blk.sort_values(["e", "d", "o", "K"], kind="mergesort"))
        del u, blk
    del u_all
    gc.collect()
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=CHAIN_COLUMNS)
    del parts
    out = out[CHAIN_COLUMNS]

    contracts = []
    for e in sorted(first):
        contracts.append(dict(
            e=e, first=first[e], last=last_trade[e], monthly=e in mset,
            redated_from=sorted(k for k, v in rmap.items() if v == e),
            fsp=float(fsp[e]) if e in fsp else None,
            ca_dates=ca.get(e, []),
            ca_kind={d: sorted(ca_kind.get((e, d), [])) for d in ca.get(e, [])},
            lot_revisions=lot_rev.get(e, []),
        ))
    # option premium turnover per date: sum of vol x lot x premium over all traded rows (all expiries)
    if lot_of is not None:
        lotv = np.array([lot_of.get((e, d), np.nan) for e, d in zip(tr["e"].values, tr["d"].values)])
        lotv = np.where(np.isfinite(lotv), lotv, tr["lot_raw"].values)
    else:
        lotv = tr["lot_raw"].values
    prem = np.nan_to_num(tr["prem"].values) * np.nan_to_num(lotv) * tr["V"].values
    turn = pd.Series(prem).groupby(tr["d"].values).sum()
    vols = pd.Series(tr["V"].values).groupby(tr["d"].values).sum()
    meta = dict(symbol=symbol, kind=kind, profile=profile, kit_version=KIT_VERSION, data_end=data_end,
                dates=dates, monthly=monthly, redate=rmap, fsp={k: float(v) for k, v in fsp.items()},
                contracts=contracts, spot=spot, spot_src=spot_src,
                spot_ratio_events=[dict(d=d, k=k) for d, k in sym_events],
                turnover={d: float(turn.get(d, 0.0)) for d in dates},
                volume_lots={d: float(vols.get(d, 0.0)) for d in dates},
                n_rows=len(out), build_sec=round(time.time() - t0, 1))
    if verbose:
        print(f"{symbol} [{profile}] rows {len(out):,} build {meta['build_sec']}s", flush=True)
    return out, meta


CHAIN_COLUMNS = ["d", "e", "e_raw", "K", "o", "settle", "close", "high", "low", "vol", "oi_lots", "lot", "lot_raw",
                 "nsess", "dte", "fwd", "s_pcp", "noarb", "pcp_ok", "has_pair", "pcp_dev", "in_range", "stale",
                 "iv_ref", "iv_ok", "mark", "trade", "trade_loose", "iv", "delta", "monthly", "ca"]


def _write_parquet(df, path, meta):
    import pyarrow as pa
    import pyarrow.parquet as pq
    t = pa.Table.from_pandas(df, preserve_index=False)
    md = dict(t.schema.metadata or {})
    md[b"ai_assisted"] = b"true"
    md[b"optkit"] = json.dumps(meta, default=str).encode()
    t = t.replace_schema_metadata(md)
    tmp = path + ".tmp"
    pq.write_table(t, tmp, compression="zstd")
    os.replace(tmp, path)


def _read_meta(path):
    import pyarrow.parquet as pq
    md = pq.read_schema(path).metadata or {}
    return json.loads(md.get(b"optkit", b"{}").decode())


def chain_path(symbol):
    return os.path.join(CHAIN_DIR, f"{symbol}.parquet")


def save_chain(chain, meta):
    os.makedirs(CHAIN_DIR, exist_ok=True)
    m = {k: v for k, v in meta.items() if k not in ("turnover", "volume_lots")}
    _write_parquet(chain, chain_path(meta["symbol"]), m)


def clean_chain(symbol, profile="kit", use_cache=True, columns=None):
    """Cleaned option rows of one underlying (all expiries, before each contract's expiry day).
    profile "kit" is cached in chains/<SYMBOL>.parquet; "round3" is built in memory.

    Columns: d, e (re-dated expiry), e_raw, K, o (0 CE / 1 PE), settle, close, high, low,
      vol (volume, lots), oi_lots, lot (repaired lot of (e, d)), lot_raw, nsess (sessions d -> e),
      dte (calendar days), fwd (put-call-parity forward of (d, e)), s_pcp (PCP spot = fwd x disc),
      noarb (static + monotone + vertical + convexity screen), pcp_ok (|parity dev| <= 1%),
      has_pair (both CE and PE quoted), pcp_dev, in_range (traded rows: settle inside [low, high] +/- 1 tick),
      stale (untraded, settle unchanged from the previous print, > 2 ticks), mark (usable as a mark:
      noarb & (pcp_ok | no pair) & not stale), trade (strict entry screen: noarb & pcp_ok & vol>0 &
      OI>0 & in_range), trade_loose (as trade but pcp only where both sides exist), iv, delta
      (Black-76, trading-day clock), monthly (e is a monthly expiry), ca (contract has a corporate
      action somewhere in its life; per-date detail in contracts(symbol)).
    Liquidity thresholds (vol >= 25/50 lots, OI >= 50 lots) are applied by the simulator."""
    if profile == "kit" and use_cache and os.path.exists(chain_path(symbol)):
        return pd.read_parquet(chain_path(symbol), columns=columns)
    ch, meta = build_chain(symbol, profile)
    if profile == "kit" and use_cache:
        save_chain(ch, meta)
    return ch if columns is None else ch[columns]


def rescreen(chain, pcp_tol=0.01):
    """Recompute pcp_ok / mark / trade / trade_loose of a kit chain with another parity tolerance
    (pcp_dev is stored per row; the IV-smile reference keeps the 1% build tolerance).  Use BEFORE
    building a Chain:  ch = Chain(sym, rescreen(clean_chain(sym), 0.015), chain_meta(sym)).
    A non-default tolerance must be pre-registered (it is a tunable)."""
    c = chain.copy()
    dev = c["pcp_dev"].to_numpy(float)
    with np.errstate(invalid="ignore"):
        pcp_ok = np.abs(dev) <= float(pcp_tol)
    has_pair = c["has_pair"].to_numpy(bool)
    iv_ok, iv_ref = c["iv_ok"].to_numpy(bool), c["iv_ref"].to_numpy(bool)
    noarb, stale = c["noarb"].to_numpy(bool), c["stale"].to_numpy(bool)
    base = noarb & (c["vol"].to_numpy(float) > 0) & (c["oi_lots"].to_numpy(float) > 0) & c["in_range"].to_numpy(bool)
    c["pcp_ok"] = pcp_ok
    c["mark"] = noarb & ~stale & (pcp_ok | (~has_pair & (iv_ok | ~iv_ref)))
    c["trade"] = base & pcp_ok
    c["trade_loose"] = base & (pcp_ok | (~has_pair & iv_ok & iv_ref))
    return c


def chain_meta(symbol):
    """metadata stored with chains/<SYMBOL>.parquet (monthly expiries, redate map, FSP, contracts)."""
    return _read_meta(chain_path(symbol))


def contracts(symbol):
    """per-contract table: e, first, last, monthly, redated_from, fsp, ca_dates, ca_kind, lot_revisions"""
    return pd.DataFrame(chain_meta(symbol)["contracts"])


# ======================================================================================= features
FEATURE_COLUMNS = [
    "date", "symbol", "kind", "spot_raw", "spot_src", "spot_adj", "adj_src", "adj_factor", "ret_adj", "rv20",
    "front", "next", "nsess_front", "nsess_next", "dte_front", "dte_next", "is_expiry_day",
    "fwd_front", "fwd_next", "s_pcp_front", "iv_front", "iv_next", "iv_front_n", "iv_front_gap", "iv_front_traded",
    "iv_next_n", "iv_next_gap", "iv_next_traded", "lot_front", "step_front", "oi_lots_front",
    "opt_turnover_rs", "opt_volume_lots", "ca_front", "ca_front_ahead", "ca_front_next_date", "ca_next",
    "ca_next_ahead", "ca_today", "lot_rev_front_ahead", "glitch",
]


def _atm_from_strikes(K, iv, F, max_gap=0.03):
    """IV at K = F: linear in log-strike between the bracketing strikes; one-sided only if the
    nearest strike is within max_gap (log) of F.  Returns (iv, gap)."""
    if len(K) == 0 or not np.isfinite(F) or F <= 0:
        return np.nan, np.nan
    j = int(np.searchsorted(K, F))
    lf = math.log(F)
    if 0 < j < len(K):
        k0, k1 = K[j - 1], K[j]
        gap = min(abs(lf - math.log(k0)), abs(math.log(k1) - lf))
        if k1 == k0:
            return float(iv[j]), gap
        w = (lf - math.log(k0)) / (math.log(k1) - math.log(k0))
        return float(iv[j - 1] + w * (iv[j] - iv[j - 1])), gap
    kk, vv = (K[0], iv[0]) if j == 0 else (K[-1], iv[-1])
    gap = abs(math.log(kk) - lf)
    return (float(vv), gap) if gap <= max_gap else (np.nan, gap)


def atm_iv(chain, pairs):
    """ATM IV (Black-76, trading-day clock) at K = forward for (d, e) pairs of a kit chain.
    Strike IV = mean of the CE/PE IVs that pass `mark`; strikes with a traded option (vol > 0) are
    used when >= 2 exist, otherwise all markable strikes ('traded' False).
    Returns DataFrame [d, e, iv, n, gap, traded, fwd, s_pcp]."""
    pf = pd.DataFrame(list(pairs), columns=["d", "e"]).dropna().drop_duplicates()
    if pf.empty:
        return pd.DataFrame(columns=["d", "e", "iv", "n", "gap", "traded", "fwd", "s_pcp"])
    sub = chain.merge(pf, on=["d", "e"])
    fw = sub.groupby(["d", "e"])[["fwd", "s_pcp"]].first()
    sub = sub[sub["mark"].values & np.isfinite(sub["iv"].values) & (sub["iv"].values > 0)]
    sk = sub.assign(tr=sub["vol"] > 0).groupby(["d", "e", "K"]).agg(iv=("iv", "mean"), tr=("tr", "any")).reset_index()
    rows = []
    for (d, e), g in sk.groupby(["d", "e"], sort=False):
        F = float(fw.loc[(d, e), "fwd"])
        gt = g[g["tr"]]
        use, traded = (gt, True) if len(gt) >= 2 else (g, False)
        K = use["K"].to_numpy(float)
        v, gap = _atm_from_strikes(K, use["iv"].to_numpy(float), F)
        rows.append((d, e, v, len(use), gap, traded))
    r = pd.DataFrame(rows, columns=["d", "e", "iv", "n", "gap", "traded"])
    r = r.merge(fw.reset_index(), on=["d", "e"], how="right")
    return r


def build_features(symbol, chain, meta):
    """Per-date feature table of one underlying (see FEATURE_COLUMNS / API.md).  Point-in-time except
    the *_ahead corporate-action flags (CA ex-dates are announced weeks ahead; treated as known)."""
    dates = list(meta["dates"])
    kind = meta["kind"]
    f = pd.DataFrame({"date": dates})
    f["symbol"] = symbol
    f["kind"] = kind
    f["spot_raw"] = f["date"].map(meta["spot"]).astype(float)
    f["spot_src"] = f["date"].map(meta["spot_src"])
    adj = adj_close_series(symbol) if kind == "stock" else None
    if adj is not None:
        a = f["date"].map(adj.to_dict()).astype(float)
        f["adj_src"] = np.where(a.notna(), "adj_close", "raw_fallback")
        f["spot_adj"] = a.where(a.notna(), f["spot_raw"])
    else:
        f["adj_src"] = "raw" if kind == "index" else "raw_fallback"
        f["spot_adj"] = f["spot_raw"]
    f["adj_factor"] = f["spot_raw"] / f["spot_adj"]
    f["ret_adj"] = np.log(f["spot_adj"]).diff()
    f["rv20"] = f["ret_adj"].rolling(RV_N, min_periods=RV_N).std() * math.sqrt(TD)
    mon = np.array(meta["monthly"])
    j = np.searchsorted(mon, np.array(dates), side="right")          # first monthly strictly after d
    f["front"] = [mon[k] if k < len(mon) else None for k in j]
    f["next"] = [mon[k + 1] if k + 1 < len(mon) else None for k in j]
    for c, col in (("front", "nsess_front"), ("next", "nsess_next")):
        ok_ = f[c].notna()
        f[col] = np.nan
        f.loc[ok_, col] = n_sessions(f.loc[ok_, "date"].values, f.loc[ok_, c].values)
    f["dte_front"] = [dte(d, e) if e else np.nan for d, e in zip(f["date"], f["front"])]
    f["dte_next"] = [dte(d, e) if e else np.nan for d, e in zip(f["date"], f["next"])]
    f["is_expiry_day"] = f["date"].isin(set(meta["monthly"]))
    pairs = list(zip(f["date"], f["front"])) + list(zip(f["date"], f["next"]))
    at = atm_iv(chain, pairs).set_index(["d", "e"])
    for c, sfx in (("front", "front"), ("next", "next")):
        k = pd.MultiIndex.from_arrays([f["date"].values, f[c].values])
        sub = at.reindex(k)
        f[f"iv_{sfx}"] = sub["iv"].values
        f[f"iv_{sfx}_n"] = sub["n"].values
        f[f"iv_{sfx}_gap"] = sub["gap"].values
        f[f"iv_{sfx}_traded"] = sub["traded"].values
        f[f"fwd_{sfx}"] = sub["fwd"].values
        if sfx == "front":
            f["s_pcp_front"] = sub["s_pcp"].values
    fr = chain.merge(f[["date", "front"]].rename(columns={"date": "d", "front": "e"}), on=["d", "e"])
    gq = fr.groupby("d")
    f["lot_front"] = f["date"].map(gq["lot"].median())
    f["oi_lots_front"] = f["date"].map(gq["oi_lots"].sum())
    steps = {}
    for d, g in gq:
        F = g["fwd"].iloc[0]
        ks = np.unique(g["K"].values)
        if np.isfinite(F):
            near = ks[np.abs(ks / F - 1.0) <= 0.10]
            ks = near if len(near) >= 3 else ks
        if len(ks) >= 2:
            dk = np.round(np.diff(ks), 6)
            vals, cnts = np.unique(dk, return_counts=True)
            steps[d] = float(vals[np.argmax(cnts)])
    f["step_front"] = f["date"].map(steps)
    f["opt_turnover_rs"] = f["date"].map(meta["turnover"]).astype(float)
    f["opt_volume_lots"] = f["date"].map(meta["volume_lots"]).astype(float)
    ca = {c["e"]: c["ca_dates"] for c in meta["contracts"]}
    lr = {c["e"]: [x[0] for x in c["lot_revisions"]] for c in meta["contracts"]}
    all_ca = set(x for v in ca.values() for x in v)

    def _flags(d, e):
        cs = ca.get(e, []) if e else []
        ahead = [c for c in cs if d < c <= e] if e else []
        return bool(cs), bool(ahead), (min(ahead) if ahead else None)

    fl = [_flags(d, e) for d, e in zip(f["date"], f["front"])]
    f["ca_front"] = [x[0] for x in fl]
    f["ca_front_ahead"] = [x[1] for x in fl]
    f["ca_front_next_date"] = [x[2] for x in fl]
    fl = [_flags(d, e) for d, e in zip(f["date"], f["next"])]
    f["ca_next"] = [x[0] for x in fl]
    f["ca_next_ahead"] = [x[1] for x in fl]
    f["ca_today"] = f["date"].isin(all_ca)
    f["lot_rev_front_ahead"] = [bool(e) and any(d < x <= e for x in lr.get(e, [])) for d, e in zip(f["date"], f["front"])]
    gl = glitch_days() if kind == "stock" else set()
    f["glitch"] = [(symbol, d) in gl for d in f["date"]]
    return f[FEATURE_COLUMNS]


def feature_path(symbol):
    return os.path.join(FEAT_DIR, f"{symbol}.parquet")


def load_features(symbol):
    """cached per-date features (features/<SYMBOL>.parquet)"""
    return pd.read_parquet(feature_path(symbol))


def all_symbols():
    """every underlying with a by_symbol file except SKIP_SYMBOLS (304 - 2)"""
    s = sorted(os.path.basename(p)[:-8] for p in glob.glob(os.path.join(BYSYM, "*.parquet")))
    return [x for x in s if x not in SKIP_SYMBOLS]


# ======================================================================================= universe
_TURN = None


def turnover_panel(rebuild=False):
    """dates x symbols option premium turnover (Rs/session), NaN where the symbol had no options."""
    global _TURN
    if _TURN is not None and not rebuild:
        return _TURN
    if os.path.exists(TURNOVER_CACHE) and not rebuild:
        _TURN = pd.read_parquet(TURNOVER_CACHE)
        return _TURN
    cols = {}
    for s in all_symbols():
        p = feature_path(s)
        if os.path.exists(p):
            x = pd.read_parquet(p, columns=["date", "opt_turnover_rs"])
            cols[s] = x.set_index("date")["opt_turnover_rs"]
    _TURN = pd.DataFrame(cols).sort_index()
    _write_parquet(_TURN.reset_index().rename(columns={"index": "date"}), TURNOVER_CACHE,
                   {"note": "option premium turnover Rs per session (sum vol x lot x settle)"})
    _TURN = pd.read_parquet(TURNOVER_CACHE)
    return _TURN


def _turnover_frame():
    t = turnover_panel()
    if "date" in t.columns:
        t = t.set_index("date")
    return t.sort_index()


_SECTORS = None


def sector_map():
    """symbol -> sector from the static config.SECTOR_MAP in the repo (parsed with ast, config.py is
    NOT imported), extended through RENAMES (old symbols inherit the new name's sector) and
    SECTOR_SUPPLEMENT for 9 delisted names.  Indices map to 'Index'."""
    global _SECTORS
    if _SECTORS is not None:
        return _SECTORS
    tree = ast.parse(open(CONFIG_PY).read())
    sm = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SECTOR_MAP" for t in node.targets):
            sm = ast.literal_eval(node.value)
            break
    m = {}
    if sm:
        for sec, syms in sm.items():
            for s in syms:
                m.setdefault(s, sec)
    for old, new in reversed(RENAMES):
        if old not in m:
            tgt = new
            while tgt not in m and tgt in dict(RENAMES):
                tgt = dict(RENAMES)[tgt]
            if tgt in m:
                m[old] = m[tgt]
    for s, sec in SECTOR_SUPPLEMENT.items():
        m.setdefault(s, sec)
    for s in INDICES:
        m[s] = "Index"
    _SECTORS = m
    return m


def liquid_universe(date_, n=50, lookback=60, min_days=40, include_indices=False):
    """Top-n underlyings by mean option premium turnover over the `lookback` sessions strictly BEFORE
    date_ (point-in-time; a missing session counts as zero), requiring options on >= min_days of
    them and on the last session before date_.  Returns DataFrame [symbol, turnover60, days, rank,
    sector] sorted by rank."""
    t = _turnover_frame()
    i = int(np.searchsorted(t.index.values.astype("U10"), str(date_), side="left"))
    if i == 0:
        return pd.DataFrame(columns=["symbol", "turnover60", "days", "rank", "sector"])
    win = t.iloc[max(0, i - lookback):i]
    cnt = win.notna().sum()
    avg = win.fillna(0.0).mean()
    alive = win.iloc[-1].notna()
    el = (cnt >= min(min_days, len(win))) & alive
    if not include_indices:
        el &= ~el.index.isin(INDICES)
    r = pd.DataFrame({"symbol": avg.index, "turnover60": avg.values, "days": cnt.values})[el.values]
    r = r.sort_values(["turnover60", "symbol"], ascending=[False, True]).head(n).reset_index(drop=True)
    r["rank"] = np.arange(1, len(r) + 1)
    sm = sector_map()
    r["sector"] = r["symbol"].map(sm)
    return r


# ======================================================================================= quotes
class Chain:
    """Fast per-symbol quote store for the simulator and for strategy code.
        ch = Chain("SBIN")                       # cached kit chain + metadata
        ch = Chain("BANKNIFTY", chain, meta)     # an in-memory build_chain() result (e.g. round3)
    """

    def __init__(self, symbol, chain=None, meta=None):
        if chain is None:
            chain = clean_chain(symbol)
            meta = chain_meta(symbol)
        meta = meta or {}
        self.symbol = symbol
        self.kind = kind_of(symbol)
        self.meta = meta
        self.profile = meta.get("profile", "kit")
        c = chain.sort_values(["d", "e", "o", "K"], kind="mergesort").reset_index(drop=True)
        self.df = c
        self.K = c["K"].to_numpy(float)
        self.X = c["settle"].to_numpy(float)
        self.V = c["vol"].to_numpy(float)
        self.OIL = c["oi_lots"].to_numpy(float)
        self.LOT = c["lot"].to_numpy(float)
        self.MARK = c["mark"].to_numpy(bool)
        self.TR = c["trade"].to_numpy(bool)
        self.TRL = c["trade_loose"].to_numpy(bool)
        self.IV = c["iv"].to_numpy(float)
        self.DELTA = c["delta"].to_numpy(float)
        self.SPCP = c["s_pcp"].to_numpy(float)
        self.FWD = c["fwd"].to_numpy(float)
        d, e, o = c["d"].to_numpy(), c["e"].to_numpy(), c["o"].to_numpy()
        n = len(c)
        if n:
            chg = np.r_[True, (d[1:] != d[:-1]) | (e[1:] != e[:-1]) | (o[1:] != o[:-1])]
            st = np.flatnonzero(chg)
            en = np.r_[st[1:], n]
            self.idx = {(d[s], e[s], int(o[s])): (int(s), int(t)) for s, t in zip(st, en)}
            de = np.r_[True, (d[1:] != d[:-1]) | (e[1:] != e[:-1])]
            st2 = np.flatnonzero(de)
            en2 = np.r_[st2[1:], n]
            self.idx_de = {(d[s], e[s]): (int(s), int(t)) for s, t in zip(st2, en2)}
        else:
            self.idx, self.idx_de = {}, {}
        if meta.get("dates"):
            self.dates = sorted(meta["dates"])
        else:
            pc = panel_close(symbol)
            self.dates = sorted(set(d.tolist()) | (set(pc.index) if pc is not None else set()))
        self.date_set = set(self.dates)
        self.monthly = list(meta.get("monthly", sorted(c.loc[c["monthly"], "e"].unique())))
        self.fsp = dict(meta.get("fsp", {}))
        self.ca = {x["e"]: list(x["ca_dates"]) for x in meta.get("contracts", [])}
        if meta.get("spot"):
            self.spot = dict(meta["spot"])
        else:
            pc = panel_close(symbol)
            self.spot = pc["close"].to_dict() if pc is not None else {}

    # -------------------------------------------------------------- lookups
    def row(self, d, e, K, o):
        """row index of (d, e, K, o) or -1; o = 0 CE / 1 PE (or 'CE'/'PE')"""
        if isinstance(o, str):
            o = 0 if o == "CE" else 1
        r = self.idx.get((d, e, int(o)))
        if r is None:
            return -1
        s, t = r
        j = s + int(np.searchsorted(self.K[s:t], K - 1e-9))
        if j < t and abs(self.K[j] - K) < 1e-6:
            return j
        return -1

    def quote(self, d, e, K, o):
        """dict(settle, vol, oi_lots, lot, mark, trade, trade_loose, iv, delta, s_pcp, fwd) or None"""
        j = self.row(d, e, K, o)
        if j < 0:
            return None
        return dict(settle=self.X[j], vol=self.V[j], oi_lots=self.OIL[j], lot=self.LOT[j], mark=bool(self.MARK[j]),
                    trade=bool(self.TR[j]), trade_loose=bool(self.TRL[j]), iv=self.IV[j], delta=self.DELTA[j],
                    s_pcp=self.SPCP[j], fwd=self.FWD[j])

    def mark(self, d, e, K, o):
        """clean mark (settle passing the price screens) or None"""
        j = self.row(d, e, K, o)
        return float(self.X[j]) if j >= 0 and self.MARK[j] else None

    def day(self, d, e=None):
        """chain rows of date d (and expiry e) as a DataFrame"""
        if e is not None:
            r = self.idx_de.get((d, e))
            return self.df.iloc[r[0]:r[1]] if r else self.df.iloc[0:0]
        return self.df[self.df["d"].values == d]

    def front(self, d, strict=True):
        """first monthly expiry > d (strict) or >= d"""
        i = bisect_right(self.monthly, d) if strict else bisect_left(self.monthly, d)
        return self.monthly[i] if i < len(self.monthly) else None

    def next_monthly(self, d, strict=True):
        f = self.front(d, strict)
        if f is None:
            return None
        i = self.monthly.index(f) + 1
        return self.monthly[i] if i < len(self.monthly) else None

    def settlement(self, e, d):
        """cash-settlement value of expiry e (bmc): FSP, else panel close on e, else panel close on d"""
        if e in self.fsp:
            return float(self.fsp[e]), "fsp"
        if e in self.spot:
            return float(self.spot[e]), "panel"
        return float(self.spot[d]), "panel_next"

    def ca_dates(self, e):
        return self.ca.get(e, [])


from bisect import bisect_left, bisect_right                              # noqa: E402


# ======================================================================================= simulator
DEFAULT_RULES = dict(
    pt=None,                 # profit-take: P&L >= pt x max profit (credit structures: x credit)
    stop_mult=None,          # stop: loss >= stop_mult x credit (debit structures: x debit)
    time_exit=None,          # exit at the first session with sessions-to-expiry <= time_exit
    forced_exit=STOCK_FORCED_EXIT,   # stocks: out no later than this many sessions before expiry (>= 4)
    slip_mult=1.0,           # 2.0 = the 2x slippage sensitivity
    min_vol=None,            # entry-leg volume (lots); None = 50 index / 25 stock
    min_oi_lots=MIN_OI_LOTS,
    entry_screen="auto",     # "trade" (strict: parity required), "trade_loose" (parity where both sides
                             # exist, IV-smile check otherwise) or "auto" = trade for indices, trade_loose for stocks
    end_date=DATA_END,       # window end: open positions close at that day's marks
    require_credit=False,    # skip structures that do not collect a net credit
    expiry_day_addon=True,   # index: reserve +2% exposure per short leg if held into expiry day (>= 2024-11-20)
    margin_spot="pcp",       # notional for exposure margin: "pcp" (parity spot) or "panel" (panel close)
    skip_ca=True,            # stocks: skip if any leg's contract has a corporate action in [entry, last day]
)


def _norm_legs(legs):
    out = []
    for lg in legs:
        if isinstance(lg, dict):
            e, K, o, side, qty = lg["e"], lg["K"], lg["o"], lg["side"], lg.get("qty", 1)
        else:
            e, K, o, side = lg[:4]
            qty = lg[4] if len(lg) > 4 else 1
        if isinstance(o, str):
            o = 0 if o.upper() == "CE" else 1
        out.append(dict(e=str(e), K=float(K), o=int(o), side=int(np.sign(side)), qty=int(qty)))
    return out


def _payoff(legs, ST):
    v = 0.0
    for lg in legs:
        intr = max(ST - lg["K"], 0.0) if lg["o"] == 0 else max(lg["K"] - ST, 0.0)
        v += lg["side"] * lg["qty"] * intr
    return v


def structure_risk(legs, credit):
    """(payoff_min, payoff_max, max_loss, width) per unit for a same-expiry structure with net
    `credit` (+ received / - paid).  payoff_max = inf if net long calls."""
    ks = sorted(set(lg["K"] for lg in legs))
    grid = [0.0] + ks + [ks[-1] * 2.0 + 1.0]
    vals = [_payoff(legs, s) for s in grid]
    call_slope = sum(lg["side"] * lg["qty"] for lg in legs if lg["o"] == 0)
    pmin = min(vals)
    pmax = math.inf if call_slope > 0 else max(vals)
    return pmin, pmax, -(pmin + credit), max(0.0, -pmin)


def _reject(cand, reason, **kw):
    r = dict(ok=False, reason=reason, entry_date=cand.get("entry_date"), symbol=cand.get("symbol"),
             priority=cand.get("priority", 0.0), group=cand.get("group"), tag=cand.get("tag"))
    r.update(kw)
    return r


def _sim_one(ch, cand, R):
    kind = ch.kind
    d0 = str(cand["entry_date"])
    legs = _norm_legs(cand["legs"])
    sym = ch.symbol
    if cand.get("symbol") not in (None, sym):
        return _reject(cand, "symbol_mismatch")
    rr = dict(R)
    for k_ in ("pt", "stop_mult", "time_exit"):
        if k_ in cand:
            rr[k_] = cand[k_]
    if not legs:
        return _reject(cand, "no_legs")
    exps = sorted(set(lg["e"] for lg in legs))
    if len(exps) > 1:
        return _reject(cand, "multi_expiry_not_supported")
    e = exps[0]
    if d0 not in ch.date_set:
        return _reject(cand, "no_data_on_entry_date")
    end = min(str(rr["end_date"] or DATA_END), ch.dates[-1])
    k_end = bisect_right(ch.dates, end) - 1               # last data date of the symbol <= window end
    end = ch.dates[k_end] if k_end >= 0 else end
    if d0 >= end:
        return _reject(cand, "entry_on_or_after_window_end")
    if d0 >= e:
        return _reject(cand, "expired")
    ns0 = int(n_sessions(d0, e))
    forced = max(int(rr["forced_exit"]), STOCK_FORCED_EXIT) if kind == "stock" else None
    if kind == "stock" and ns0 <= forced:
        return _reject(cand, "inside_forced_exit_window")
    # last day the position can be held (for CA screening / margin reservation)
    if kind == "stock":
        last_hold = shift_session(e, -forced) or e
    else:
        last_hold = e
    if rr["time_exit"] is not None:
        te = shift_session(e, -int(rr["time_exit"]))
        if te is not None:
            last_hold = min(last_hold, te)
    if rr["skip_ca"] and kind == "stock":
        for c in ch.ca_dates(e):
            if d0 <= c <= max(last_hold, d0):
                return _reject(cand, "corporate_action", ca_date=c)
    min_vol = MIN_VOL[kind] if rr["min_vol"] is None else float(rr["min_vol"])
    es = rr["entry_screen"]
    if es == "auto":
        es = "trade" if kind == "index" else "trade_loose"
    scr = ch.TR if es == "trade" else ch.TRL
    rows, px, lots_ = [], [], set()
    for lg in legs:
        j = ch.row(d0, e, lg["K"], lg["o"])
        if j < 0:
            return _reject(cand, "no_quote", leg=(lg["K"], lg["o"]))
        if not scr[j]:
            return _reject(cand, "price_screen", leg=(lg["K"], lg["o"]))
        if ch.V[j] < min_vol:
            return _reject(cand, "volume", leg=(lg["K"], lg["o"]))
        if ch.OIL[j] < float(rr["min_oi_lots"]):
            return _reject(cand, "open_interest", leg=(lg["K"], lg["o"]))
        rows.append(j)
        px.append(float(ch.X[j]))
        lots_.add(float(ch.LOT[j]))
    if len(lots_) != 1:
        return _reject(cand, "lot_mismatch")
    lot = lots_.pop()
    mult = float(rr["slip_mult"])
    fills = [slip_fill(p, "SELL" if lg["side"] < 0 else "BUY", kind, mult) for lg, p in zip(legs, px)]
    credit = sum(-lg["side"] * lg["qty"] * f for lg, f in zip(legs, fills))
    call_slope = sum(lg["side"] * lg["qty"] for lg in legs if lg["o"] == 0)
    if call_slope < 0:
        return _reject(cand, "undefined_risk_net_short_calls")
    pmin, pmax, max_loss, width = structure_risk(legs, credit)
    if max_loss <= 0:
        return _reject(cand, "no_risk_quote")
    if rr["require_credit"] and credit <= 0:
        return _reject(cand, "no_credit")
    max_profit = math.inf if pmax is math.inf else pmax + credit
    ref = credit if credit > 0 else -credit
    if rr["margin_spot"] == "panel" and d0 in ch.spot:
        S_m = float(ch.spot[d0])
    else:
        S_m = float(ch.SPCP[rows[0]]) if np.isfinite(ch.SPCP[rows[0]]) else float(ch.spot.get(d0, np.nan))
    n_short = sum(lg["qty"] for lg in legs if lg["side"] < 0)
    expo = EXPOSURE[kind]
    if (kind == "index" and rr["expiry_day_addon"] and e >= EXPIRY_DAY_ADDON_FROM
            and (rr["time_exit"] is None or int(rr["time_exit"]) <= 0)):
        expo += EXPIRY_DAY_ADDON
    margin_unit = width + expo * S_m * n_short + max(0.0, -credit)

    # -------------------------------------------------------------- daily walk
    i0 = bisect_right(ch.dates, d0)
    last = list(px)
    path_d = [d0]
    path_v = [sum(lg["side"] * lg["qty"] * (p - f) for lg, p, f in zip(legs, px, fills))]
    exit_reason, exit_px, exit_d, settle_exit = None, None, None, False
    checks = missing = 0
    for t in ch.dates[i0:]:
        if t > end:
            break
        if kind == "index" and t >= e:
            ST, ssrc = ch.settlement(e, t)
            exit_px = [max(ST - lg["K"], 0.0) if lg["o"] == 0 else max(lg["K"] - ST, 0.0) for lg in legs]
            exit_reason, exit_d, settle_exit = "expiry", t, True
            break
        cur = [ch.mark(t, e, lg["K"], lg["o"]) for lg in legs]
        for j_, v in enumerate(cur):
            if v is not None:
                last[j_] = v
        allm = all(v is not None for v in cur)
        if allm:
            checks += 1
        else:
            missing += 1
        ns = int(n_sessions(t, e))
        reason = None
        if allm:
            pnl = credit + sum(lg["side"] * lg["qty"] * v for lg, v in zip(legs, cur))
            if rr["pt"] is not None:
                tgt = rr["pt"] * (max_profit if max_profit is not math.inf else ref)
                if pnl >= tgt:
                    reason = "pt"
            if reason is None and rr["stop_mult"] is not None and -pnl >= rr["stop_mult"] * ref:
                reason = "stop"
        if reason is None:
            due = None
            if rr["time_exit"] is not None and ns <= int(rr["time_exit"]):
                due = "time"
            if kind == "stock" and ns <= forced:
                due = due or "forced"
            if due:
                if allm:
                    reason = due
                elif kind == "stock" and ns <= 1:
                    # last session before a physically settled expiry: exit on whatever exists
                    fb = []
                    for lg, v, lv in zip(legs, cur, last):
                        j = ch.row(t, e, lg["K"], lg["o"])
                        fb.append(v if v is not None else (float(ch.X[j]) if j >= 0 else lv))
                    cur = fb
                    reason = due + "_unclean"
        if reason is None and t == end:
            cur = [v if v is not None else lv for v, lv in zip(cur, last)]
            reason = "end"
        if reason is not None:
            exit_px, exit_reason, exit_d = list(cur), reason, t
            break
        path_d.append(t)
        path_v.append(sum(lg["side"] * lg["qty"] * (lv - f) for lg, lv, f in zip(legs, last, fills)))
    if exit_reason is None:                               # ran out of data before the window end
        exit_px, exit_reason, exit_d = list(last), "data_end", path_d[-1]
        if exit_d == d0:
            return _reject(cand, "no_exit_day")
    if settle_exit:
        exit_fill = list(exit_px)
        exit_orders = []
        exercise = [(x, exit_d, lg["qty"]) for lg, x in zip(legs, exit_px) if lg["side"] > 0 and x > 0]
    else:
        exit_fill = [slip_fill(p, "BUY" if lg["side"] < 0 else "SELL", kind, mult) for lg, p in zip(legs, exit_px)]
        exit_orders = [(f, "BUY" if lg["side"] < 0 else "SELL", exit_d, lg["qty"]) for lg, f in zip(legs, exit_fill)]
        exercise = []
    gross_unit = sum(lg["side"] * lg["qty"] * (xf - f) for lg, xf, f in zip(legs, exit_fill, fills))
    path_d.append(exit_d)
    path_v.append(gross_unit)
    legs_out = []
    for lg, p, f, xp, xf in zip(legs, px, fills, exit_px, exit_fill):
        legs_out.append(dict(lg, entry_px=p, entry_fill=f, exit_px=xp, exit_fill=xf))
    return dict(
        ok=True, reason="", symbol=sym, kind=kind, entry_date=d0, exit_date=exit_d, exit_reason=exit_reason,
        expiry=e, legs=legs_out, lot=lot, credit=credit,
        exit_cost=sum(-lg["side"] * lg["qty"] * xf for lg, xf in zip(legs, exit_fill)),
        gross_unit=gross_unit, max_loss_unit=max_loss, width_unit=width, margin_unit=margin_unit,
        max_profit_unit=max_profit, payoff_min=pmin, spot_entry=S_m, nsess_entry=ns0, dte_entry=dte(d0, e),
        last_hold=last_hold, path_d=path_d, path_v=path_v,
        entry_orders=[(f, "SELL" if lg["side"] < 0 else "BUY", d0, lg["qty"]) for lg, f in zip(legs, fills)],
        exit_orders=exit_orders, exercise=exercise, checks=checks, missing_marks=missing,
        priority=cand.get("priority", 0.0), group=cand.get("group"), tag=cand.get("tag"),
        lots_hint=cand.get("lots"), meta=cand.get("meta", {}),
    )


def simulate(chain, candidates, rules=None):
    """Simulate candidate positions independently of any portfolio (per unit of the structure).
    chain: Chain; candidates: iterable of dicts
        {entry_date: ISO, legs: [(expiry, strike, 'CE'|'PE', +1 long / -1 short, qty=1), ...],
         priority: float (lower = first; the allocator's ordering), group: hashable (optional cap key),
         tag: str, meta: dict (copied to the trade row), lots: int (for sizing='fixed'),
         pt / stop_mult / time_exit: per-candidate rule overrides}
    rules: overrides of DEFAULT_RULES.  Returns a list of dicts; ok=False rows carry `reason`."""
    R = dict(DEFAULT_RULES)
    R.update(rules or {})
    return [_sim_one(chain, c, R) for c in candidates]


def tradable_rows(day, kind="stock", screen="auto", min_vol=None, min_oi_lots=MIN_OI_LOTS):
    """Rows of a day chain (Chain.day(d, e)) that the simulator would accept as entry legs."""
    if screen == "auto":
        screen = "trade" if kind == "index" else "trade_loose"
    mv = MIN_VOL[kind] if min_vol is None else float(min_vol)
    m = day[screen].values & (day["vol"].values >= mv) & (day["oi_lots"].values >= float(min_oi_lots))
    return day[m]


def pick_strike(day, o, target_strike=None, target_delta=None, kind="stock", screen="auto", min_vol=None,
                min_oi_lots=MIN_OI_LOTS, beyond=None, direction=0):
    """The entry-eligible strike of type o (0 CE / 1 PE) nearest target_strike, or nearest |delta| =
    target_delta (delta from the cached Black-76 IV).  beyond / direction: only strikes strictly above
    (direction=+1) or below (direction=-1) `beyond` (e.g. a wing beyond the short strike).
    Returns the chain row (Series) or None."""
    r = tradable_rows(day, kind, screen, min_vol, min_oi_lots)
    r = r[r["o"].values == int(o)]
    if beyond is not None and direction:
        r = r[(r["K"].values - beyond) * direction > 0]
    if r.empty:
        return None
    if target_delta is not None:
        dv = np.abs(r["delta"].values.astype(float))
        ok_ = np.isfinite(dv)
        if not ok_.any():
            return None
        r = r[ok_]
        j = int(np.argmin(np.abs(dv[ok_] - abs(target_delta))))
    else:
        j = int(np.argmin(np.abs(r["K"].values - float(target_strike))))
    return r.iloc[j]


def simulate_universe(symbols, make_candidates, rules=None, verbose=False):
    """Memory-safe loop: for each symbol, ONE at a time, ch = Chain(symbol) and f = load_features(symbol),
    candidates = make_candidates(ch, f) (list of candidate dicts, see simulate), sims += simulate(...);
    the chain is released before the next symbol.  Returns the list of all simulation results."""
    out = []
    for s in symbols:
        if not os.path.exists(chain_path(s)):
            continue
        ch = Chain(s)
        f = load_features(s) if os.path.exists(feature_path(s)) else None
        cands = list(make_candidates(ch, f) or [])
        for c in cands:
            c.setdefault("symbol", s)
        res = simulate(ch, cands, rules)
        out.extend(res)
        if verbose:
            print(f"{s}: {len(cands)} candidates, {sum(r['ok'] for r in res)} simulated", flush=True)
        del ch, f, cands
        gc.collect()
    return out


def trade_charges(sim, units, entry_only=False):
    """all-in charges (Rs) of a simulated position at `units` (= lots x lot)"""
    c = sum(order_charges(p, units * q, d, s) for p, s, d, q in sim["entry_orders"])
    if entry_only:
        return c
    c += sum(order_charges(p, units * q, d, s) for p, s, d, q in sim["exit_orders"])
    c += sum(exercise_stt(x, units * q, d) for x, d, q in sim["exercise"])
    return c


def legs_str(legs):
    return ";".join(f"{'S' if lg['side'] < 0 else 'L'}{'C' if lg['o'] == 0 else 'P'}{lg['K']:g}"
                    f"{'x' + str(lg['qty']) if lg['qty'] != 1 else ''}@{lg['entry_px']:.2f}" for lg in legs)


# ======================================================================================= allocator
_DATA_DATES = None


def data_dates(start=None, end=None):
    """option-data dates (underlying-panel calendar, 1,410 days 2021-01-01..2026-09-18) in [start, end]"""
    global _DATA_DATES
    if _DATA_DATES is None:
        _DATA_DATES = sorted(pd.read_parquet(PANEL, columns=["trade_date"])["trade_date"].unique())
    return [d for d in _DATA_DATES if (start is None or d >= start) and (end is None or d <= end)]


def allocate(sims, start=None, end=None, capital=CAPITAL, margin_cap=MARGIN_CAP, max_loss_cap=MAX_LOSS_CAP,
             sizing="max_loss", risk_budget=None, one_per_underlying=True, sector_cap=None, sectors=None,
             max_per_group=None, max_open=None, no_entry_on_last_day=True, calendar=None):
    """Walk the calendar: (1) release positions whose exit_date is today (exits at the close, before
    entries), (2) accept today's candidates in priority order subject to one position per underlying,
    the optional per-sector cap (sectors: symbol -> sector, default sector_map()), max_per_group
    (cap on accepted trades per candidate `group` key), max_open, the max-loss cap and the margin cap,
    (3) mark open positions to market.
    sizing: "max_loss" lots = floor(min(risk_budget or cap, cap) / max_loss_per_lot);
            "round3"   lots = max(1, round(risk_budget / ml)), reduced until <= cap (round-3 rule);
            "fixed"    lots = candidate `lots` (capped); or a callable(sim) -> lots (capped).
    Lots are reduced to fit the free margin (0 -> skip).  Returns (trades DataFrame, daily DataFrame,
    log dict of skip counts)."""
    from collections import Counter, defaultdict
    ok_sims = [s for s in sims if s.get("ok")]
    if calendar is None:
        if start is None:
            start = min((s["entry_date"] for s in ok_sims), default=DATA_START)
        if end is None:
            end = max((s["exit_date"] for s in ok_sims), default=DATA_END)
        days = data_dates(start, end)
    else:
        days = sorted(calendar)
    sec = sectors if sectors is not None else (sector_map() if sector_cap else {})
    by_day = defaultdict(list)
    for k, s in enumerate(ok_sims):
        by_day[s["entry_date"]].append((float(s.get("priority") or 0.0), k, s))
    for v in by_day.values():
        v.sort(key=lambda x: (x[0], x[1]))
    open_pos, trades, daily = [], [], []
    log = Counter()
    gcount = Counter()
    realized = 0.0
    last_day = days[-1] if days else None
    for t in days:
        for pos in [p for p in open_pos if p["exit_date"] <= t]:
            realized += pos["net"]
            trades.append(pos["row"])
            open_pos.remove(pos)
        if not (no_entry_on_last_day and t == last_day):
            for _, _, s in by_day.get(t, []):
                symb = s["symbol"]
                if one_per_underlying and any(p["symbol"] == symb for p in open_pos):
                    log["one_per_underlying"] += 1
                    continue
                if max_open is not None and len(open_pos) >= max_open:
                    log["max_open"] += 1
                    continue
                sct = sec.get(symb) if sec else None
                if sector_cap is not None and sct is not None and \
                        sum(1 for p in open_pos if p["sector"] == sct) >= sector_cap:
                    log["sector_cap"] += 1
                    continue
                gk = s.get("group")
                if max_per_group is not None and gk is not None and gcount[gk] >= max_per_group:
                    log["group_cap"] += 1
                    continue
                lot = s["lot"]
                ml_lot = s["max_loss_unit"] * lot
                m_lot = s["margin_unit"] * lot
                if sizing == "round3":
                    budget = risk_budget if risk_budget is not None else 20_000.0
                    lots = max(1, int(round(budget / ml_lot)))
                    while lots > 0 and lots * ml_lot > max_loss_cap:
                        lots -= 1
                elif sizing == "fixed":
                    lots = int(s.get("lots_hint") or 0)
                elif callable(sizing):
                    lots = int(sizing(s))
                else:
                    tgt = min(risk_budget if risk_budget is not None else max_loss_cap, max_loss_cap)
                    lots = int(math.floor(tgt / ml_lot + 1e-9))
                while lots > 0 and lots * ml_lot > max_loss_cap + 1e-6:
                    lots -= 1
                if lots <= 0:
                    log["one_lot_over_max_loss"] += 1
                    continue
                free = margin_cap - sum(p["margin"] for p in open_pos)
                if lots * m_lot > free:
                    lots = int(free // m_lot)
                    if lots <= 0:
                        log["margin_cap"] += 1
                        continue
                units = int(round(lots * lot))
                ent_chg = trade_charges(s, units, entry_only=True)
                chg = trade_charges(s, units)
                gross = s["gross_unit"] * units
                net = gross - chg
                row = dict(
                    symbol=symb, sector=sct if sct is not None else sector_map().get(symb),
                    entry_date=s["entry_date"], exit_date=s["exit_date"], expiry=s["expiry"],
                    exit_reason=s["exit_reason"], legs=legs_str(s["legs"]), lots=lots, lot=lot, units=units,
                    credit=round(s["credit"], 4), exit_cost=round(s["exit_cost"], 4),
                    gross=round(gross, 2), charges=round(chg, 2), net=round(net, 2),
                    max_loss=round(s["max_loss_unit"] * units, 2), margin=round(lots * m_lot, 2),
                    width=s["width_unit"], dte_entry=s["dte_entry"], nsess_entry=s["nsess_entry"],
                    spot_entry=round(s["spot_entry"], 2), checks=s["checks"], missing_marks=s["missing_marks"],
                    priority=s.get("priority"), group=str(gk) if gk is not None else None, tag=s.get("tag"),
                )
                for mk, mv in (s.get("meta") or {}).items():
                    row.setdefault(mk, mv)
                pv = dict(zip(s["path_d"], s["path_v"]))
                open_pos.append(dict(symbol=symb, sector=row["sector"], exit_date=s["exit_date"],
                                     margin=lots * m_lot, units=units, ent_chg=ent_chg, net=net, pv=pv,
                                     lastv=s["path_v"][0], row=row))
                if gk is not None:
                    gcount[gk] += 1
                log["accepted"] += 1
        unreal = 0.0
        for p in open_pos:
            v = p["pv"].get(t)
            if v is not None:
                p["lastv"] = v
            unreal += p["lastv"] * p["units"] - p["ent_chg"]
        daily.append(dict(date=t, realized=round(realized, 2), unrealized=round(unreal, 2),
                          equity=round(capital + realized + unreal, 2),
                          margin=round(sum(p["margin"] for p in open_pos), 2), n_open=len(open_pos)))
    for pos in open_pos:                     # still open after the calendar (should not happen)
        log["open_at_end"] += 1
        trades.append(dict(pos["row"], exit_reason=pos["row"]["exit_reason"] + "_beyond_calendar"))
    tr = pd.DataFrame(trades)
    if len(tr):
        tr = tr.sort_values(["entry_date", "symbol"], kind="mergesort").reset_index(drop=True)
    return tr, pd.DataFrame(daily), dict(log)


# ======================================================================================= report
def _months(a, b):
    return list(pd.period_range(a[:7], b[:7], freq="M").astype(str))


def max_drawdown(equity, start_level=None):
    """min over t of equity_t - running peak (peak floored at the start level). Rs, <= 0."""
    if equity is None or len(equity) == 0:
        return 0.0
    v = np.asarray(equity, dtype=float)
    base = v[0] if start_level is None else start_level
    peak = np.maximum.accumulate(np.maximum(v, base))
    return float((v - peak).min())


def stats(trades, daily, d_from, d_to, capital=CAPITAL):
    """Statistics of trades ENTERED in [d_from, d_to] and the daily MTM equity in that window."""
    trades = trades if (trades is not None and len(trades) and "entry_date" in trades) else pd.DataFrame()
    daily = daily if (daily is not None and len(daily) and "date" in daily) else pd.DataFrame()
    tr = trades[(trades["entry_date"] >= d_from) & (trades["entry_date"] <= d_to)] if len(trades) else trades
    dl = daily[(daily["date"] >= d_from) & (daily["date"] <= d_to)] if len(daily) else daily
    years = max((pd.Timestamp(d_to) - pd.Timestamp(d_from)).days, 1) / 365.25
    out = dict(period=f"{d_from}..{d_to}", years=round(years, 3), trades=0, wins=0, win_pct=0.0, pf=0.0, net=0.0,
               pct_per_year=0.0, max_dd=0.0, worst_month_realized=0.0, worst_month_mtm=0.0,
               positive_months=0, months=len(_months(d_from, d_to)), positive_months_pct=0.0,
               trades_per_year=0.0, top3_share=np.nan, avg_win=0.0, avg_loss=0.0, worst_trade=0.0,
               best_trade=0.0, profitable_years=0, years_with_trades=0, exit_reasons={})
    if len(dl):
        eq = dl["equity"].to_numpy(float)
        start_eq = eq[0] if len(eq) else capital
        prev = daily[daily["date"] < d_from]["equity"]
        base = float(prev.iloc[-1]) if len(prev) else capital
        out["max_dd"] = round(max_drawdown(np.r_[base, eq], base), 2)
        me = dl.assign(m=dl["date"].str[:7]).groupby("m")["equity"].last()
        mchg = me.diff()
        mchg.iloc[0] = me.iloc[0] - base
        out["worst_month_mtm"] = round(float(mchg.min()), 2)
    if tr is None or len(tr) == 0:
        return out
    net = tr["net"].to_numpy(float)
    w = net[net > 0].sum()
    l_ = -net[net < 0].sum()
    m = tr.groupby(tr["exit_date"].str[:7])["net"].sum()
    allm = _months(d_from, d_to)
    mm = m.reindex(allm).fillna(0.0)
    y = tr.groupby(tr["exit_date"].str[:4])["net"].sum()
    top3 = np.sort(net)[::-1][:3].sum()
    out.update(trades=int(len(tr)), wins=int((net > 0).sum()), win_pct=round(100.0 * float((net > 0).mean()), 2),
               pf=round(float(w / l_), 3) if l_ > 0 else float("inf"), net=round(float(net.sum()), 2),
               pct_per_year=round(100.0 * float(net.sum()) / capital / years, 2),
               worst_month_realized=round(float(mm.min()), 2), positive_months=int((mm > 0).sum()),
               positive_months_pct=round(100.0 * float((mm > 0).mean()), 1),
               trades_per_year=round(len(tr) / years, 2),
               top3_share=round(float(top3 / net.sum()), 3) if net.sum() > 0 else np.nan,
               avg_win=round(float(net[net > 0].mean()), 2) if (net > 0).any() else 0.0,
               avg_loss=round(float(net[net <= 0].mean()), 2) if (net <= 0).any() else 0.0,
               worst_trade=round(float(net.min()), 2), best_trade=round(float(net.max()), 2),
               profitable_years=int((y > 0).sum()), years_with_trades=int(len(y)),
               exit_reasons=tr["exit_reason"].value_counts().to_dict())
    return out


def yearly(trades, daily=None, capital=CAPITAL):
    """Calendar years (exit-date attribution), each starting from Rs2L: trades, wins, win%, net,
    end value, positive / negative months, worst month, max DD (daily MTM within the year)."""
    rows = []
    trades = trades if (trades is not None and len(trades) and "exit_date" in trades) else \
        pd.DataFrame(columns=["exit_date", "net"])
    yrs = sorted(set(trades["exit_date"].str[:4]) if len(trades) else set())
    if daily is not None and len(daily):
        yrs = sorted(set(yrs) | set(daily["date"].str[:4]))
    for y in yrs:
        g = trades[trades["exit_date"].str[:4] == y] if len(trades) else trades
        mm = g.groupby(g["exit_date"].str[:7])["net"].sum() if len(g) else pd.Series(dtype=float)
        dd = 0.0
        if daily is not None and len(daily):
            dy = daily[daily["date"].str[:4] == y]
            prev = daily[daily["date"] < f"{y}-01-01"]["equity"]
            base = float(prev.iloc[-1]) if len(prev) else capital
            if len(dy):
                dd = max_drawdown(np.r_[base, dy["equity"].to_numpy(float)], base)
        net = float(g["net"].sum()) if len(g) else 0.0
        rows.append(dict(year=y, trades=int(len(g)), wins=int((g["net"] > 0).sum()) if len(g) else 0,
                         win_pct=round(100.0 * float((g["net"] > 0).mean()), 1) if len(g) else np.nan,
                         net=round(net, 2), end_value=round(capital + net, 2),
                         positive_months=int((mm > 0).sum()), negative_months=int((mm < 0).sum()),
                         worst_month=round(float(mm.min()), 2) if len(mm) else 0.0, max_dd=round(dd, 2)))
    return pd.DataFrame(rows)


def monthly_last3y(trades, start_month="2023-11", end_month="2026-09", capital=CAPITAL):
    """Months start_month..end_month (exit-date attribution) from Rs2L at the end of the month before
    start_month: trades closed, wins, net, running_value (Rs2L + cumulative net: fixed-rupee sizing,
    profits retained) and running_value_compounded (each month's net / Rs2L compounded)."""
    rows = []
    trades = trades if (trades is not None and len(trades) and "exit_date" in trades) else \
        pd.DataFrame(columns=["exit_date", "net"])
    v = vc = capital
    for mth in _months(start_month + "-01", end_month + "-01"):
        g = trades[trades["exit_date"].str[:7] == mth] if len(trades) else trades
        net = float(g["net"].sum()) if len(g) else 0.0
        v += net
        vc *= (1.0 + net / capital)
        rows.append(dict(month=mth, trades_closed=int(len(g)), wins=int((g["net"] > 0).sum()) if len(g) else 0,
                         net=round(net, 2), running_value=round(v, 2), running_value_compounded=round(vc, 2)))
    return pd.DataFrame(rows)


def split_stats(trades, daily, capital=CAPITAL, is_range=IS_RANGE, oos_range=OOS_RANGE):
    return {"IS": stats(trades, daily, *is_range, capital=capital),
            "OOS": stats(trades, daily, *oos_range, capital=capital),
            "ALL": stats(trades, daily, is_range[0], oos_range[1], capital=capital)}


def spearman(a, b):
    """Spearman rank correlation (average ranks for ties), NaN-pairs dropped."""
    s = pd.DataFrame({"a": list(a), "b": list(b)}).dropna()
    if len(s) < 3:
        return np.nan
    ra, rb = s["a"].rank().to_numpy(), s["b"].rank().to_numpy()
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def report(trades, daily, capital=CAPITAL, is_range=IS_RANGE, oos_range=OOS_RANGE,
           last3y=("2023-11", "2026-09")):
    """dict(yearly=DataFrame, monthly_last3y=DataFrame, stats={'IS','OOS','ALL'})"""
    return dict(yearly=yearly(trades, daily, capital), monthly_last3y=monthly_last3y(trades, *last3y, capital=capital),
                stats=split_stats(trades, daily, capital, is_range, oos_range))


# ======================================================================================= build CLI
def _rss_mb():
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return float("nan")


def build_symbol(symbol, skip_existing=False):
    """build + cache chains/<SYMBOL>.parquet and features/<SYMBOL>.parquet; returns a log dict"""
    import resource
    if skip_existing and os.path.exists(chain_path(symbol)) and os.path.exists(feature_path(symbol)):
        return dict(symbol=symbol, skipped=True)
    t0 = time.time()
    ch, meta = build_chain(symbol, "kit")
    t1 = time.time()
    save_chain(ch, meta)
    feat = build_features(symbol, ch, meta)
    os.makedirs(FEAT_DIR, exist_ok=True)
    _write_parquet(feat, feature_path(symbol), {"symbol": symbol, "kit_version": KIT_VERSION})
    t2 = time.time()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    out = dict(symbol=symbol, rows=len(ch), contracts=len(meta["contracts"]),
               ca_contracts=sum(1 for c in meta["contracts"] if c["ca_dates"]),
               chain_sec=round(t1 - t0, 1), feat_sec=round(t2 - t1, 1), rss_mb=round(_rss_mb(), 0),
               peak_rss_mb=round(peak, 0), chain_mb=round(os.path.getsize(chain_path(symbol)) / 1e6, 2))
    del ch, feat, meta
    gc.collect()
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="optkit cache builder (one symbol at a time)")
    ap.add_argument("cmd", choices=["build", "turnover"])
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--log", default=os.path.join(KIT_DIR, "build_log.csv"))
    a = ap.parse_args(argv)
    if a.cmd == "turnover":
        t = turnover_panel(rebuild=True)
        print("turnover panel", t.shape)
        return
    syms = all_symbols() if a.all else (a.symbols or [])
    sessions()
    rows = []
    for s in syms:
        try:
            r = build_symbol(s, a.skip_existing)
        except Exception as exc:                    # keep going; the log records the failure
            r = dict(symbol=s, error=f"{type(exc).__name__}: {exc}")
        rows.append(r)
        print(json.dumps(r), flush=True)
        hdr = not os.path.exists(a.log)
        pd.DataFrame([r]).to_csv(a.log, mode="a", header=hdr, index=False)


if __name__ == "__main__":
    main()
