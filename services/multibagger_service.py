# services/multibagger_service.py
# Orchestrates data fetching and profile building for the Multibagger Radar.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.

import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import List, Optional

import yfinance as yf
import pandas as pd

from research.radar_types import CompanyRadarProfile, FinancialTrend
from research.radar_scorer import finalize_profile
from research import market_cap_store

logger = logging.getLogger(__name__)

_INR_CR = 1e7   # 1 Crore = 10 million


def _first_scalar(value):
    """Coerce a possibly Series/DataFrame cell to a float scalar, else None.

    yfinance intermittently returns duplicate row labels or MultiIndex/duplicate
    columns under rate-limiting, so a cell expected to be scalar comes back as a
    Series/DataFrame — ``float()`` on which raises "cannot convert the series to
    float" and kills the whole profile. Take the first non-null element instead.
    """
    try:
        if value is None:
            return None
        if isinstance(value, pd.DataFrame):
            value = pd.Series(value.to_numpy().ravel())
        if isinstance(value, pd.Series):
            value = value.dropna()
            if value.empty:
                return None
            value = value.iloc[0]
        if isinstance(value, str):
            return None
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _close_at(df, offset=-1):
    """Return the Close price at positional ``offset`` as a float, or None.

    Guards against yfinance returning MultiIndex/duplicate 'Close' columns, which
    make ``df['Close']`` a DataFrame so ``df['Close'].iloc[offset]`` is a Series
    and ``float()`` on it raises "cannot convert the series to float".
    """
    if df is None:
        return None
    try:
        col = df["Close"]
    except (KeyError, TypeError):
        return None
    if isinstance(col, pd.DataFrame):
        if col.shape[1] == 0:
            return None
        col = col.iloc[:, 0]
    try:
        return _first_scalar(col.iloc[offset])
    except (IndexError, KeyError):
        return None


def _resolve_market_cap_cr(symbol, mc_raw):
    """Market cap (Crores) from a raw yfinance value, with last-known fallback.

    A live value is remembered for future runs. When the live fetch returns
    nothing (transient ``Ticker.info`` failure) we fall back to the last-known
    good value instead of returning None — a null would bury the symbol as
    DATA_INCOMPLETE (rank -1) and flip the whole run to PARTIAL, even though the
    value is usually fetchable again minutes later (SYRMA, 2026-08-18). Market
    cap barely moves day-to-day, so reusing a recent real value is far safer
    than dropping the company from research entirely.
    """
    market_cap_cr = round(mc_raw / _INR_CR, 1) if mc_raw else None
    if market_cap_cr is not None and market_cap_cr > 0:
        market_cap_store.remember(symbol, market_cap_cr)
        return market_cap_cr
    recalled = market_cap_store.recall(symbol)
    if recalled is not None:
        logger.info(
            "market cap for %s unavailable this run — using last-known %.1f Cr",
            symbol, recalled,
        )
    return recalled


def _sector_for_symbol(symbol: str) -> str:
    """Look up sector from config.SECTOR_MAP. Returns 'Unknown' if not found."""
    try:
        from config import SECTOR_MAP
        for sector, symbols in SECTOR_MAP.items():
            if symbol in symbols:
                return sector
    except Exception:
        pass
    return "Unknown"


def _extract_trend(ticker_obj, row_labels: list, metric_name: str,
                   is_margin: bool = False,
                   divisor_labels: Optional[list] = None) -> Optional[FinancialTrend]:
    """
    Extract a multi-year FinancialTrend from yfinance financials.

    is_margin: if True, divide values by divisor_labels (e.g. Operating Income / Total Revenue).
    Returns None if data is unavailable or fewer than 2 years of data.
    """
    try:
        fin = ticker_obj.financials
        if fin is None or fin.empty:
            return None

        # yfinance can return duplicate row labels / columns under rate-limiting;
        # collapse to the first occurrence so each cell stays scalar (a duplicate
        # label makes .loc[label] a DataFrame → float() on a Series later crashes).
        if fin.index.duplicated().any():
            fin = fin[~fin.index.duplicated(keep="first")]
        if fin.columns.duplicated().any():
            fin = fin.loc[:, ~fin.columns.duplicated(keep="first")]

        # Find the correct row label
        values_raw = None
        used_label = None
        for label in row_labels:
            if label in fin.index:
                values_raw = fin.loc[label]
                used_label = label
                break

        if values_raw is None:
            return None

        # If margin, get divisor
        divisor_raw = None
        if is_margin and divisor_labels:
            for dlabel in divisor_labels:
                if dlabel in fin.index:
                    divisor_raw = fin.loc[dlabel]
                    break

        # Columns are dates — sort ascending
        cols = sorted(values_raw.index)
        years = []
        values = []

        for col in cols:
            try:
                yr = "FY{}".format(pd.Timestamp(col).year)
                v = _first_scalar(values_raw[col])
                if is_margin and divisor_raw is not None:
                    d = _first_scalar(divisor_raw[col])
                    if d is not None and d != 0 and v is not None:
                        v = round((v / d) * 100, 1)   # as %
                    else:
                        v = None
                years.append(yr)
                values.append(v)
            except Exception:
                continue

        if len(values) < 2:
            return None

        # Compute YoY growth rates
        growth_rates = [None]
        for i in range(1, len(values)):
            if values[i - 1] is not None and values[i] is not None and values[i - 1] != 0:
                gr = round((values[i] / values[i - 1] - 1) * 100, 1)
                growth_rates.append(gr)
            else:
                growth_rates.append(None)

        # Is the trend accelerating?
        valid_rates = [r for r in growth_rates if r is not None]
        is_accelerating = (
            len(valid_rates) >= 2
            and valid_rates[-1] is not None
            and valid_rates[-2] is not None
            and valid_rates[-1] > valid_rates[-2]
        )

        return FinancialTrend(
            metric_name=metric_name,
            years=years,
            values=values,
            growth_rates=growth_rates,
            is_accelerating=is_accelerating,
            latest_value=values[-1] if values else None,
            evidence_quality="REPORTED" if not is_margin else "DERIVED",
        )
    except Exception as exc:
        logger.debug("Trend extraction failed for %s: %s", metric_name, exc)
        return None


def _extract_fcf(ticker_obj) -> Optional[float]:
    """Derive Free Cash Flow (Crores) = Operating CF + Capex (Capex is negative)."""
    try:
        cf = ticker_obj.cashflow
        if cf is None or cf.empty:
            return None

        # Collapse duplicate row labels (see _extract_trend) so .loc[label] stays a
        # Series and the latest non-null value coerces cleanly to a scalar.
        if cf.index.duplicated().any():
            cf = cf[~cf.index.duplicated(keep="first")]

        ocf_labels = ['Operating Cash Flow', 'Cash From Operating Activities']
        cap_labels = ['Capital Expenditure', 'Purchase Of Property Plant And Equipment']

        ocf_val = None
        cap_val = None

        for label in ocf_labels:
            if label in cf.index:
                ocf_val = _first_scalar(cf.loc[label])
                break

        for label in cap_labels:
            if label in cf.index:
                cap_val = _first_scalar(cf.loc[label])
                break

        if ocf_val is None:
            return None

        capex = cap_val if cap_val is not None else 0
        fcf = ocf_val + capex   # capex is already negative in yfinance
        return round(fcf / _INR_CR, 1)
    except Exception:
        return None


def _extract_ebitda_margin_latest(revenue_trend, ebitda_trend) -> Optional[float]:
    """Extract the latest EBITDA margin from trends if both are present."""
    if (ebitda_trend is not None and revenue_trend is not None
            and ebitda_trend.latest_value is not None
            and revenue_trend.latest_value is not None
            and revenue_trend.latest_value != 0):
        return round(ebitda_trend.latest_value / revenue_trend.latest_value * 100, 1)
    return None


def build_company_profile(symbol: str) -> Optional[CompanyRadarProfile]:
    """
    Build a CompanyRadarProfile for one symbol.

    Data sources (all read-only from trading layer):
    1. fetch.get_fundamentals(symbol) — ROE, ROCE, D/E, EPS growth, Revenue growth, PE, market cap
    2. yf.Ticker.financials — multi-year Revenue, EBITDA (Operating Income), PAT (Net Income)
    3. yf.Ticker.cashflow — FCF
    4. market_data.get_candles — OHLCV for technical indicators
    5. opportunity_finder.score_single — OUR score, RSI, ADX, vol_ratio (READ-ONLY)
    6. vivek_equity_tool.get_vivek_state — VIVEK signal (READ-ONLY)
    7. config.SECTOR_MAP — sector classification

    Returns None if data is so incomplete that the profile is unusable.
    """
    try:
        from fetch import get_fundamentals
        from market_data import get_candles
        from opportunity_finder import score_single
        from strategy.vivek_equity_tool import get_vivek_state

        # 1. Fundamentals
        fund = get_fundamentals(symbol)

        # 2. Multi-year trends via yfinance direct
        ticker = yf.Ticker("{}.NS".format(symbol))
        revenue_trend = _extract_trend(
            ticker,
            row_labels=["Total Revenue", "Revenue"],
            metric_name="Revenue",
        )
        ebitda_trend = _extract_trend(
            ticker,
            row_labels=["Operating Income", "EBIT"],
            metric_name="EBITDA (Operating Income)",
        )
        pat_trend = _extract_trend(
            ticker,
            row_labels=["Net Income", "Net Income Common Stockholders"],
            metric_name="PAT (Net Income)",
        )
        ebitda_margin_trend = _extract_trend(
            ticker,
            row_labels=["Operating Income", "EBIT"],
            metric_name="EBITDA Margin (%)",
            is_margin=True,
            divisor_labels=["Total Revenue", "Revenue"],
        )

        # 3. FCF
        fcf_cr = _extract_fcf(ticker)

        # 4. OHLCV for technical indicators
        df = get_candles(symbol, interval="1d", days=400)

        # 5. OUR score (READ-ONLY)
        our_score = None
        our_setup_type = None
        vol_ratio = None
        rsi = None
        adx = None
        ema200 = None
        ret_1m_pct = None

        if df is not None and len(df) >= 50:
            try:
                result = score_single(df)
                if result is not None:
                    sc, ind, _levels, setup_type = result
                    our_score = int(sc)
                    our_setup_type = setup_type
                    vol_ratio = ind.get("vol_ratio")
                    rsi = ind.get("rsi")
                    adx = ind.get("adx")
                    ema200 = ind.get("ema200")
                    ret_1m_pct = ind.get("ret_1m")
            except Exception as exc:
                logger.debug("score_single failed for %s: %s", symbol, exc)

        # 6. VIVEK state (READ-ONLY)
        vivek_signal = None
        vivek_trend = None
        vivek_golden_cross = None
        vivek_ema_alignment = None

        if df is not None and len(df) >= 40:
            try:
                vs = get_vivek_state(df)
                vivek_signal = vs.get("signal")
                vivek_trend = vs.get("trend")
                vivek_golden_cross = vs.get("golden_cross")
                vivek_ema_alignment = vs.get("ema_alignment")
            except Exception as exc:
                logger.debug("get_vivek_state failed for %s: %s", symbol, exc)

        # Price vs 200DMA %
        price_vs_200d_pct = None
        if df is not None and len(df) >= 200 and ema200 is not None and ema200 > 0:
            price = _close_at(df, -1)
            if price is not None:
                price_vs_200d_pct = round((price / ema200 - 1) * 100, 1)

        # 3M return
        ret_3m_pct = None
        if df is not None and len(df) >= 63:
            price = _close_at(df, -1)
            price_63 = _close_at(df, -63)
            if price is not None and price_63 is not None and price_63 > 0:
                ret_3m_pct = round((price / price_63 - 1) * 100, 1)

        # 7. Sector
        sector = _sector_for_symbol(symbol)

        # Market cap in Crores — resolved with a last-known-good fallback for
        # transient yfinance info failures (see _resolve_market_cap_cr).
        market_cap_cr = _resolve_market_cap_cr(symbol, fund.get("market_cap"))

        # Latest EBITDA margin
        ebitda_margin_latest_pct = _extract_ebitda_margin_latest(revenue_trend, ebitda_trend)
        # Also from margin trend if available
        if ebitda_margin_latest_pct is None and ebitda_margin_trend is not None:
            ebitda_margin_latest_pct = ebitda_margin_trend.latest_value

        # Build profile
        profile = CompanyRadarProfile(
            symbol=symbol,
            company_name=fund.get("name", symbol),
            sector=sector,
            yf_sector=fund.get("sector", "Unknown"),
            industry=fund.get("industry", "Unknown"),
            market_cap_cr=market_cap_cr,

            revenue_trend=revenue_trend,
            ebitda_trend=ebitda_trend,
            pat_trend=pat_trend,
            ebitda_margin_trend=ebitda_margin_trend,

            revenue_growth_pct=fund.get("revenue_growth"),
            eps_growth_pct=fund.get("eps_growth"),

            roe_pct=fund.get("roe"),
            roce_pct=fund.get("roce"),
            debt_to_equity=fund.get("debt_to_equity"),
            pe_trailing=fund.get("pe") if fund.get("pe", 0) > 0 else None,
            fcf_cr=fcf_cr,
            ebitda_margin_latest_pct=ebitda_margin_latest_pct,

            our_score=our_score,
            our_setup_type=our_setup_type,
            vol_ratio=vol_ratio,
            rsi=rsi,
            adx=adx,
            ema200=ema200,
            price_vs_200d_pct=price_vs_200d_pct,
            ret_1m_pct=ret_1m_pct,
            ret_3m_pct=ret_3m_pct,

            vivek_signal=vivek_signal,
            vivek_trend=vivek_trend,
            vivek_golden_cross=vivek_golden_cross,
            vivek_ema_alignment=vivek_ema_alignment,

            data_timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        )

        # Run all scoring and classification
        finalize_profile(profile)

        return profile

    except Exception as exc:
        logger.warning("build_company_profile failed for %s: %s", symbol, exc)
        return None


def get_radar_candidates(
    universe: Optional[List[str]] = None,
    n: int = 30,
    max_workers: int = 3,
) -> List[CompanyRadarProfile]:
    """
    Build radar profiles for a universe of stocks.

    Default universe: top 80 opportunities from opportunity_finder (pre-filtered).
    Builds profiles in parallel (max_workers=3 to avoid API rate limits).
    Returns top-n sorted by multibagger_radar_score descending.

    Caching is handled at the Streamlit layer via @st.cache_data.
    """
    if universe is None:
        try:
            from opportunity_finder import get_top_opportunities
            opps = get_top_opportunities(n=80)
            universe = [o["symbol"] for o in opps][:80]
        except Exception:
            from config import WATCHLIST
            universe = list(WATCHLIST)[:80]

    if not universe:
        return []

    profiles = []
    stats = {"fetched": 0, "failed": 0}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(build_company_profile, sym): sym for sym in universe}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                profile = future.result()
                if profile is not None:
                    profiles.append(profile)
                    stats["fetched"] += 1
                else:
                    stats["failed"] += 1
            except Exception as exc:
                logger.warning("Profile future failed for %s: %s", sym, exc)
                stats["failed"] += 1
            time.sleep(0.05)   # polite rate limit

    logger.info(
        "Radar scan complete: %d fetched, %d failed, %d returned",
        stats["fetched"], stats["failed"], min(n, len(profiles)),
    )

    profiles.sort(key=lambda p: p.multibagger_radar_score, reverse=True)
    return profiles[:n]
