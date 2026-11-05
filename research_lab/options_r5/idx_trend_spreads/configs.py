"""
configs.py -- pre-registered grid for the trend-conditioned index credit-spread study.

ai_assisted: true

The family spec has six axes: trend state {T200, S50, BOTH} x side rule {TS, UP} x short strike
{0.75, 1.0 SD} x entry window {9-21, 4-8 sessions} x profit-take {50%, none} x gate
{none, IV_td - RV20 >= 0} = 96 combinations, above the 64-config cap.  Every value of every
axis is kept by running, inside each of the 6 (trend state x side rule) cells, the HALF-FRACTION
of the four two-level axes with defining relation I = -ABCD (codes: k 0.75=-1/1.0=+1,
window 4-8=-1/9-21=+1, pt none=-1/50%=+1, gate none=-1/on=+1; keep runs whose code product is
-1).  Resolution IV: main effects are not aliased with each other or with two-way interactions.
-> 6 x 8 = 48 trend configs (selectable) + 16 CONTROL configs (not selectable): the same 8
spread settings without the trend filter, C-P = bull put spread always (round 2's unconditional
put-write), C-B = both a bull put and a bear call spread (independent positions) always.
Total 64.

Fixed for every config: wing +0.5 SD beyond the short, stop when loss >= 2 x credit (EOD, from
the day after entry), NIFTY + BANKNIFTY monthly in one Rs2L account.
"""
import itertools

STATES = ("T200", "S50", "BOTH")
SIDE_RULES = ("TS", "UP")
K_LEVELS = (0.75, 1.0)
WIN_LEVELS = ("4-8", "9-21")
PT_LEVELS = (None, 0.5)
GATE_LEVELS = (None, 0.0)
STOP = 2.0


def _code(v, levels):
    return -1 if v == levels[0] else +1


def in_fraction(k, win, pt, gate):
    return (_code(k, K_LEVELS) * _code(win, WIN_LEVELS) * _code(pt, PT_LEVELS)
            * _code(gate, GATE_LEVELS)) == -1


COMBOS = [c for c in itertools.product(K_LEVELS, WIN_LEVELS, PT_LEVELS, GATE_LEVELS) if in_fraction(*c)]


def _tag(k, win, pt, gate):
    return f"k{k:g}|w{win}|pt{'N' if pt is None else int(pt * 100)}|g{'N' if gate is None else f'{gate:g}'}"


def trend_cfg(state, side, k, win, pt, gate):
    return dict(id=f"{state}|{side}|{_tag(k, win, pt, gate)}", kind="trend", state=state, side=side,
                k=k, win=win, pt=pt, gate=gate, stop=STOP)


def control_cfg(ctrl, k, win, pt, gate):
    return dict(id=f"C-{ctrl}|{_tag(k, win, pt, gate)}", kind="control", ctrl=ctrl,
                k=k, win=win, pt=pt, gate=gate, stop=STOP)


TREND = [trend_cfg(s, r, *c) for s in STATES for r in SIDE_RULES for c in COMBOS]
CONTROL = [control_cfg(x, *c) for x in ("P", "B") for c in COMBOS]
ALL = TREND + CONTROL
BY_ID = {c["id"]: c for c in ALL}


def matched_control(cfg):
    """UP (puts only) -> C-P; TS (trend side) -> C-B; same spread settings."""
    ctrl = "P" if cfg["side"] == "UP" else "B"
    return control_cfg(ctrl, cfg["k"], cfg["win"], cfg["pt"], cfg["gate"])


def _flip(v, levels):
    return levels[1] if v == levels[0] else levels[0]


def neighbours(cfg):
    """One step on each axis: the two other trend states, the other side rule, and each of the
    four two-level axes flipped (these four lie outside the half-fraction and are run post-pick
    with the same code)."""
    out = []
    for s in STATES:
        if s != cfg["state"]:
            out.append(trend_cfg(s, cfg["side"], cfg["k"], cfg["win"], cfg["pt"], cfg["gate"]))
    out.append(trend_cfg(cfg["state"], _flip(cfg["side"], SIDE_RULES), cfg["k"], cfg["win"], cfg["pt"], cfg["gate"]))
    out.append(trend_cfg(cfg["state"], cfg["side"], _flip(cfg["k"], K_LEVELS), cfg["win"], cfg["pt"], cfg["gate"]))
    out.append(trend_cfg(cfg["state"], cfg["side"], cfg["k"], _flip(cfg["win"], WIN_LEVELS), cfg["pt"], cfg["gate"]))
    out.append(trend_cfg(cfg["state"], cfg["side"], cfg["k"], cfg["win"], _flip(cfg["pt"], PT_LEVELS), cfg["gate"]))
    out.append(trend_cfg(cfg["state"], cfg["side"], cfg["k"], cfg["win"], cfg["pt"], _flip(cfg["gate"], GATE_LEVELS)))
    return out


# --------------------------------------------------------------------------- selection (IS only)
IS = ("2021-01-01", "2023-12-31")
OOS = ("2024-01-01", "2026-09-18")
CAPITAL = 200_000.0


def is_checks(s1, s2):
    """s1 / s2: engine.stats() of a config on IS at 1x / 2x slippage."""
    yrs = s1["years"]
    pos_years = sum(1 for y in ("2021", "2022", "2023") if yrs.get(y, {}).get("net", 0.0) > 0)
    return {
        "win>=70": s1["win"] >= 70.0,
        "net>=10%/yr": s1["pct_per_year"] >= 10.0,
        "maxDD<=40k": s1["max_dd"] >= -40_000.0,
        "worst_month>=-20k": s1["worst_month"] >= -20_000.0,
        "trades>=20/yr": s1["trades_per_year"] >= 20.0,
        ">=2of3_years_pos": pos_years >= 2,
        "net2x>0": s2["net"] > 0.0,
    }


def selection_key(s1):
    """Score among eligible configs: worst IS calendar-year net, tie-break IS net."""
    yrs = s1["years"]
    worst = min(yrs.get(y, {}).get("net", 0.0) for y in ("2021", "2022", "2023"))
    return (worst, s1["net"])


SELECTION_RULE = (
    "IS only (2021-01-01..2023-12-31), trend configs only (controls are not selectable). "
    "Eligible = all 7 IS checks: win >= 70%; net >= 10%/yr of Rs2L; max daily-MTM drawdown <= Rs40k; "
    "worst calendar month (lower of realized-by-exit-month and month-end MTM change) >= -Rs20k; "
    ">= 20 trades/yr; >= 2 of the 3 IS calendar years net > 0; IS net > 0 at 2x slippage. "
    "Pick = eligible config with the highest worst-IS-year net (tie: higher IS net). "
    "If none is eligible: pick the config passing the most IS checks, ties broken by worst-IS-year "
    "net then IS net (the 'closest'); the verdict still follows the pass bar literally.")
