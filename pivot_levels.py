"""
pivot_levels.py — Standard floor pivot point calculator.

Floor pivots use previous session's High, Low, Close.
Display-only context: never used for scoring or filtering.
"""


def calculate_floor_pivots(high: float, low: float, close: float) -> dict:
    """
    Calculate standard floor pivot levels from previous session OHLC.

    Returns P, R1, R2, R3, S1, S2, S3 rounded to 2 decimal places.
    """
    P  = (high + low + close) / 3
    R1 = 2 * P - low
    R2 = P + (high - low)
    R3 = high + 2 * (P - low)
    S1 = 2 * P - high
    S2 = P - (high - low)
    S3 = low - 2 * (high - P)
    return {
        "P":  round(P,  2),
        "R1": round(R1, 2),
        "R2": round(R2, 2),
        "R3": round(R3, 2),
        "S1": round(S1, 2),
        "S2": round(S2, 2),
        "S3": round(S3, 2),
    }
