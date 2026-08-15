# kronos_lab — Kronos forecast experiment (RESEARCH ONLY)

Evaluates the **Kronos** financial foundation model (OHLCV path forecaster) as a
*separate, forward-looking confirmation signal* for the NSE swing screener — **without**
touching any live code.

> **Guardrails**
> - Does **not** import or modify `decision_engine.py`, `config.CRITERIA`, strategy
>   weights, or the **Multibagger Radar**.
> - Lives entirely under `kronos_lab/` and is never imported by live modules.
> - The question is *not* "can Kronos predict the next candle?" but **"does
>   Existing + Kronos improve selection of good swing trades on unseen data?"**

## What it does

Point-in-time rolling backtest comparing three arms across 1/3/5/10/20-day horizons:

| Arm | Signal | Selection rule (fixed a-priori) |
|-----|--------|---------------------------------|
| **A** | Existing technical screener (verbatim replica of `main.score_technical`) | `tech_score ≥ 35` |
| **B** | Kronos alone | `prob_up ≥ 0.5` |
| **C** | Technical **+** Kronos confirmation | A ∧ B |

Metrics: directional accuracy, mean/median return, hit rate, cross-sectional **RankIC**
(+ IC-IR), MAE/MFE, false-positive rate, performance by regime, and **probability
calibration** (does *8/10 bullish* beat *5/10*?). Verdict (**USEFUL / PROMISING / NOT
USEFUL**) is computed on a held-out **validation** tail; thresholds are never tuned on it.

## Environment

Runs in the **Kronos** virtualenv (has `torch` + Apple **MPS**; the live `venv` is left
untouched). The Kronos repo is located via `KRONOS_HOME` (default: sibling `../Kronos`).

```bash
KRONOS=/Users/…/Documents/Personal/Kronos
PYBIN="$KRONOS/.venv/bin/python"
export PYTHONPATH="$(pwd)"          # so kronos_lab can import config/technical/regime
```

## Usage

```bash
# 0. (optional) prefetch + cache OHLCV
$PYBIN kronos_lab/data_cache.py --index 100 --start 2021-01-01

# 1. smoke test (~1–2 min)
$PYBIN kronos_lab/backtest.py --quick

# 2. full overnight run (sized to hardware) + perf benchmark
$PYBIN kronos_lab/backtest.py \
    --index 100 --start 2019-01-01 \
    --max-symbols 60 --step 5 --n-samples 10 --perf

# 3. batch performance only (50/100/200 symbols)
$PYBIN kronos_lab/perf_benchmark.py
```

Key flags: `--max-symbols`, `--step` (trading-day spacing of formation dates),
`--n-samples` (Kronos sample paths), `--lookback`, `--val-frac`, `--chunk-size`
(MPS batch size), `--use-fetch` (route data through the live `fetch.get_ohlcv`).

## Outputs (repo root)

- `KRONOS_IMPLEMENTATION_REPORT.md` — method, metrics, calibration, regime, perf, verdict.
- `KRONOS_BACKTEST_RESULTS.csv` — raw per-(symbol, date, horizon) observations.

Intermediate data/cache live in `kronos_lab/data/` and `kronos_lab/_out/` (git-ignored).

## Files

| File | Role |
|------|------|
| `kronos_forecast.py` | Kronos wrapper → `{prob_up, exp_move, pred_range, votes}` (draws independent sample paths). |
| `technical_arm.py` | Verbatim replica of the existing technical score (Arm A). |
| `data_cache.py` | Multi-year adjusted OHLCV loader/cache + regime labels. |
| `metrics.py` | Pure-numpy RankIC, calibration, directional accuracy, FPR, … |
| `backtest.py` | PIT rolling harness (arms A/B/C, validation split, verdict). |
| `report_writer.py` | Renders the markdown report. |
| `perf_benchmark.py` | Batch runtime / RAM / cache benchmark. |

## Caveats

Kronos-mini (4.1M params) is the smallest release → results are a floor. Universe is
today's Nifty constituents (survivorship). Validate on a second out-of-sample window and
consider larger Kronos variants before giving Kronos any scoring weight.
