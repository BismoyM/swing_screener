#!/usr/bin/env python3
"""
gamma_lab/config.py — every operational parameter of the Gamma Move backtest.

RESEARCH TIER. Isolated from production.

WHY THIS FILE EXISTS
--------------------
The source description of the strategy is qualitative. It says "important
support or resistance", "high OI", "OI unwinding", "abnormal volume" -- it
never gives a number for any of them. A computer cannot execute an adjective.

Every numeric threshold below is therefore an ASSUMPTION MADE BY THIS
IMPLEMENTATION, not a rule stated by the source. Each is tagged:

    [PODCAST]   explicitly stated by the source description
    [RESEARCH]  taken from external/market research
    [INFERRED]  our reading of an ambiguous statement
    [OPERATIONAL] a number the source never gave, required to run at all

Nothing tagged [OPERATIONAL] may be described anywhere in the reports as
something the source specified. Sensitivity of the result to these values is
measured in the robustness phase rather than assumed away.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple


@dataclass
class GammaConfig:
    # ── universe / period ──────────────────────────────────────────────────
    start: str = "2021-01-01"
    end: str = "2026-09-18"
    # "index" = OPTIDX only, "stock" = OPTSTK only, "all" = both.
    # [OPERATIONAL] The source discusses stocks and indices; index options are
    # the cleanest data (no corporate actions) so they are reported separately.
    universe: str = "all"
    symbols: Optional[List[str]] = None

    # ── support / resistance ───────────────────────────────────────────────
    # [PODCAST] "identify an important support or resistance level".
    # [OPERATIONAL] everything about *how*:
    pivot_k: int = 3                # fractal half-width; a pivot at bar i is
                                    # only CONFIRMED at bar i+k (enforced).
    level_lookback: int = 120       # trading days of history used for levels
    level_cluster_pct: float = 0.75  # merge pivots within this % of each other
    level_min_touches: int = 2      # [OPERATIONAL] "important" == retested
    level_band_pct: float = 15.0    # ignore levels further than this from spot

    # [PODCAST] "the stock should be near that support/resistance".
    # [OPERATIONAL] the number:
    near_level_pct: float = 1.5     # |spot-level|/spot must be <= this

    # ── OI wall ────────────────────────────────────────────────────────────
    # [PODCAST] "check OI around that important price level" / "the important
    # OI can be around the level and need not be exactly one strike".
    wall_ratio: float = 1.5         # [OPERATIONAL] strike OI >= ratio x chain median
    wall_search_pct: float = 2.5    # [INFERRED] "around the level" half-width
    chain_width: int = 12           # strikes each side of ATM to consider
    # [INFERRED] The source says the important OI is AROUND the level and
    # "does not necessarily have to be exactly one strike", so more than one
    # wall strike is examined per level, strongest OI first.
    max_walls_scanned: int = 5

    # ── confirmation ───────────────────────────────────────────────────────
    # [PODCAST] confirmation = OI declining + abnormal volume + price movement.
    # [OPERATIONAL] all three thresholds:
    oi_decline_pct: float = 15.0    # OI must fall at least this % day/day
    volume_mult: float = 2.0        # volume >= mult x mean(prior vol_lookback)
    vol_lookback: int = 20
    price_move_pct: float = 0.30    # underlying move in the setup direction

    # ── expiry window ──────────────────────────────────────────────────────
    # [PODCAST] "more effective after ~15 days of the contract have passed,
    # i.e. roughly the final 1-2 weeks before expiry".
    # [INFERRED] expressed as days-to-expiry on the MONTHLY contract cycle:
    min_dte: int = 1
    max_dte: int = 15
    # Only trade the nearest expiry that satisfies the window.
    use_nearest_expiry: bool = True

    # ── liquidity ──────────────────────────────────────────────────────────
    # [RESEARCH] bhavcopy has no bid/ask; these are executability guards.
    min_option_price: float = 2.0    # ignore near-worthless premiums
    max_option_price: float = 100000.0
    min_volume_lots: int = 50        # contract must actually trade
    min_oi_lots: int = 100
    max_volume_participation: float = 2.0   # our lots <= % of that day's volume

    # ── entry ──────────────────────────────────────────────────────────────
    # [OPERATIONAL, CRITICAL] The signal is computed from the bhavcopy of day
    # D, which is only published after the close of D. The first executable
    # price is therefore the OPEN of D+1. entry_delay=1 is what makes this
    # backtest honest; setting it to 0 reproduces the classic look-ahead that
    # manufactures inflated win rates.
    entry_delay: int = 1
    entry_price_field: str = "open"

    # ── exits ──────────────────────────────────────────────────────────────
    # [PODCAST] stop = "previous swing low of the option being traded".
    # [OPERATIONAL] how the swing low is computed:
    stop_mode: str = "swing_low"     # swing_low | pct
    stop_swing_k: int = 2            # fractal half-width on the OPTION chart
    stop_swing_lookback: int = 10    # bars searched for the prior swing low
    stop_max_pct: float = 60.0       # cap: never risk more than this % of premium
    stop_min_pct: float = 5.0        # guard against a degenerate near-zero risk
    # [INFERRED] If the option is ALREADY trading at or below its previous
    # swing low when the entry fills, the source's stop rule is undefined --
    # the level it names as the stop has already broken. Skipping the trade is
    # the faithful reading. Forcing a synthetic stop instead would clamp these
    # entries to an artificially tight stop and manufacture same-day losses
    # that the described strategy would never have taken.
    skip_if_stop_above_entry: bool = True
    # [OPERATIONAL] Daily bars cannot tell us the ORDER of events inside a
    # session, so we cannot know whether the stop was hit before or after a
    # favourable move. Both bounds are reported:
    #   "low"   stop triggers if the bar's LOW pierces it  (conservative)
    #   "close" stop triggers only on the bar's CLOSE      (optimistic)
    # Measured on this dataset, the median liquid NIFTY option day has a low
    # ~27% below its own open, so the choice is not cosmetic.
    stop_trigger: str = "low"        # low | close
    # [PODCAST] "expects the move within one day, at most around two days".
    # Run as SEPARATE labelled variants -- never blended.
    exit_variant: str = "stop_2d"    # stop_only | stop_1d | stop_2d
    max_hold_days: int = 2
    # [OPERATIONAL] Held-to-expiry valuation. NSE settles on intrinsic value
    # against the underlying settlement price; the bhavcopy close on expiry day
    # is the last TRADED premium and can be hours stale on an illiquid strike.
    #   "intrinsic" settle at max(0, S-K) / max(0, K-S)   (correct, default)
    #   "close"     use the stale bhavcopy close          (for comparison only)
    # NOTE: stock options in India are PHYSICALLY settled. A position carried
    # into expiry incurs delivery obligations and exercise STT that this model
    # does NOT simulate; see GAMMA_BACKTEST_REPORT.md.
    expiry_settle_mode: str = "intrinsic"   # intrinsic | close

    # [OPERATIONAL] The source gives NO profit target. None is used. The
    # podcast's ~2x/3x examples are outcomes, not rules.
    target_pct: Optional[float] = None

    # ── costs / slippage ───────────────────────────────────────────────────
    # [RESEARCH] see costs.py for the dated Indian F&O charge schedule.
    slippage_pct: float = 2.0        # per leg, adverse, both entry and exit
    apply_costs: bool = True

    # ── sizing ─────────────────────────────────────────────────────────────
    # [OPERATIONAL] The source does not state a sizing or compounding rule.
    # Reported as separate labelled models.
    #   unit           exactly 1 lot per trade, capital never binds. This is
    #                  the PATH-INDEPENDENT view: win rate, profit factor and
    #                  the return distribution measure the SIGNAL alone, with
    #                  no feedback from the equity curve. Use it whenever two
    #                  variants are being compared.
    #   fixed_capital  constant rupee notional per trade
    #   fixed_risk     constant % of equity risked per trade
    #   compounding    constant % of equity deployed per trade
    # The three capital-bound models are path dependent: a losing start shrinks
    # later positions and therefore changes the number of trades a Rs 1,00,000
    # account can even take. That is realistic, but it makes filled-trade
    # counts non-comparable across variants, so comparisons use "unit".
    sizing: str = "fixed_risk"       # unit | fixed_capital | fixed_risk | compounding
    starting_capital: float = 100000.0
    risk_pct: float = 2.0            # % of equity risked per trade
    fixed_notional: float = 20000.0  # used by sizing="fixed_capital"
    max_concurrent: int = 5
    max_trades_per_day: int = 3
    max_position_pct: float = 25.0   # cap premium outlay per trade
    # [OPERATIONAL] NSE lots are indivisible. On a Rs 1,00,000 account a 2%
    # risk budget is frequently smaller than the risk of a SINGLE lot, which
    # would silently drop every expensive contract and leave only cheap deep-
    # OTM ones -- a severe selection distortion. One lot is therefore allowed
    # when its risk stays within max_trade_risk_pct of equity; otherwise the
    # trade is genuinely untradeable at this account size and is skipped.
    allow_single_lot: bool = True
    max_trade_risk_pct: float = 5.0
    # [OPERATIONAL] Which candidate wins when a daily/concurrency cap binds.
    # Sorting by symbol (the original behaviour) is alphabetical, not economic,
    # and the capital result's SIGN proved sensitive to it. This ranking uses
    # only information available before the fill.
    #   volume | wall | oi_drop | random | symbol
    entry_rank: str = "volume"

    # ── regime ─────────────────────────────────────────────────────────────
    # [PODCAST] speaker says market-cycle alignment matters and mentions
    # Supertrend. [OPERATIONAL] parameters and the alignment rule itself:
    regime_filter: bool = False
    regime_symbol: str = "NIFTY"
    supertrend_period: int = 10
    supertrend_mult: float = 3.0

    # ── validation ─────────────────────────────────────────────────────────
    is_end: str = "2024-12-31"       # in-sample  2021-01-01 .. 2024-12-31
    oos_start: str = "2025-01-01"    # out-of-sample 2025-01-01 .. 2026-09-18

    # ── placebo / falsification switches ───────────────────────────────────
    # Used by the bias audit; never enabled in the headline run.
    placebo_random_strike: bool = False   # ignore OI, pick a random near strike
    placebo_shuffle_days: bool = False    # trade on random days
    disable_oi_condition: bool = False    # keep S/R + vol + price, drop OI
    lookahead_probe: bool = False         # deliberately enter at D close

    seed: int = 20260918

    def label(self) -> str:
        return ("%s|%s|dte%d-%d|oi%.0f|vol%.1f|near%.2f|%s|%s"
                % (self.universe, self.exit_variant, self.min_dte, self.max_dte,
                   self.oi_decline_pct, self.volume_mult, self.near_level_pct,
                   self.sizing, "regime" if self.regime_filter else "noregime"))

    def to_dict(self) -> Dict:
        return asdict(self)


# Provenance table rendered into the rules-audit document.
PARAM_PROVENANCE: List[Tuple[str, str, str]] = [
    ("pivot_k", "OPERATIONAL", "Source says 'important level', not how to find one."),
    ("level_lookback", "OPERATIONAL", "No lookback stated."),
    ("level_min_touches", "OPERATIONAL", "'Important' operationalised as retested >=2x."),
    ("near_level_pct", "OPERATIONAL", "Source says 'near', gives no distance."),
    ("wall_ratio", "OPERATIONAL", "Source says 'high OI', gives no multiple."),
    ("wall_search_pct", "INFERRED", "Source: OI 'around the level', not one exact strike."),
    ("oi_decline_pct", "OPERATIONAL", "Source says 'OI declining', gives no rate."),
    ("volume_mult", "OPERATIONAL", "Source says 'abnormal volume', gives no multiple."),
    ("price_move_pct", "OPERATIONAL", "Source says 'corresponding price movement'."),
    ("min_dte/max_dte", "INFERRED", "From 'after ~15 days of the contract have passed'."),
    ("stop_mode", "PODCAST", "Source explicitly: previous swing low of the option."),
    ("stop_swing_k", "OPERATIONAL", "Source does not define how to find the swing low."),
    ("max_hold_days", "PODCAST", "Source: move expected within 1, at most ~2 days."),
    ("target_pct", "PODCAST", "Source states NO target; kept None deliberately."),
    ("entry_delay", "OPERATIONAL", "Required for honesty: EOD OI cannot trade same day."),
    ("slippage_pct", "RESEARCH", "No bid/ask in bhavcopy; conservative proxy."),
    ("sizing", "OPERATIONAL", "Source does not state sizing or compounding."),
    ("regime_filter", "PODCAST", "Source names market-cycle alignment as missing piece."),
    ("supertrend_period/mult", "OPERATIONAL", "Source names Supertrend, gives no settings."),
    ("chain_width", "OPERATIONAL", "Reference population for the OI-wall ratio; not stated."),
    ("expiry_settle_mode", "RESEARCH", "NSE settles at intrinsic; bhavcopy expiry close can be stale."),
    ("entry_rank", "OPERATIONAL", "Source gives no rule for choosing between simultaneous setups."),
]
