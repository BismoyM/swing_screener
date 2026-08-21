"""Tests for pivot_levels.calculate_floor_pivots."""
import pytest
from pivot_levels import calculate_floor_pivots


# Known example: H=105, L=95, C=100
# P  = (105+95+100)/3 = 100.0
# R1 = 2*100 - 95    = 105.0
# R2 = 100 + 10      = 110.0
# R3 = 105 + 2*(100-95) = 115.0
# S1 = 2*100 - 105   = 95.0
# S2 = 100 - 10      = 90.0
# S3 = 95 - 2*(105-100) = 85.0  [wait: S3 = L - 2*(H-P) = 95 - 2*(105-100) = 85]

H, L, C = 105.0, 95.0, 100.0
EXPECTED = {"P": 100.0, "R1": 105.0, "R2": 110.0, "R3": 115.0,
            "S1": 95.0, "S2": 90.0, "S3": 85.0}


def test_pivot_formula_known_values():
    result = calculate_floor_pivots(H, L, C)
    for key, val in EXPECTED.items():
        assert result[key] == pytest.approx(val, abs=0.01), f"{key}: expected {val}, got {result[key]}"


def test_r1_above_pivot():
    r = calculate_floor_pivots(H, L, C)
    assert r["R1"] > r["P"]


def test_s1_below_pivot():
    r = calculate_floor_pivots(H, L, C)
    assert r["S1"] < r["P"]


def test_r2_above_r1():
    r = calculate_floor_pivots(H, L, C)
    assert r["R2"] > r["R1"]


def test_s2_below_s1():
    r = calculate_floor_pivots(H, L, C)
    assert r["S2"] < r["S1"]


def test_returns_all_keys():
    r = calculate_floor_pivots(H, L, C)
    for key in ("P", "R1", "R2", "R3", "S1", "S2", "S3"):
        assert key in r


def test_symmetric_range():
    # Perfectly symmetric day: C == midpoint of H and L
    h, l, c = 110.0, 90.0, 100.0
    r = calculate_floor_pivots(h, l, c)
    # R1 - P should equal P - S1
    assert abs((r["R1"] - r["P"]) - (r["P"] - r["S1"])) < 0.01


def test_non_negative_levels_realistic():
    r = calculate_floor_pivots(1850.0, 1800.0, 1830.0)
    for key, val in r.items():
        assert val > 0, f"{key} should be positive, got {val}"


def test_rounding_to_two_decimals():
    r = calculate_floor_pivots(105.333, 95.111, 100.777)
    for val in r.values():
        assert round(val, 2) == val
