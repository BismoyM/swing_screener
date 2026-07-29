# Module API Reference

Function signatures, return types, and usage notes for every public function in the project. Internal helpers (prefixed `_`) are excluded.

---

## journal.py

Persistence only. All database access goes through these functions.

### `add_trade()`

```python
def add_trade(
    symbol:        str,
    entry_price:   float,
    stop_loss:     float,
    shares:        int,
    target_1:      float = None,
    target_2:      float = None,
    target_3:      float = None,
    sector:        str   = None,
    setup_notes:   str   = None,
    score:         int   = None,
    entry_date:    str   = None,   # YYYY-MM-DD; defaults to today
    setup_type:    str   = None,   # BREAKOUT|PULLBACK|MOMENTUM|REVERSAL|MEAN_REVERSION|OTHER
    stage:         str   = None,   # Added V5.2: Weinstein stage e.g. 'Stage 2'
    pattern_name:  str   = None,   # Added V5.2: detected pattern e.g. 'VCP'
    market_regime: str   = None,   # Added V5.2: BULL|SIDEWAYS|BEAR at entry
    sector_rank:   str   = None,   # Added V5.2: e.g. 'IT 2/8'
) -> int
```

Returns the new trade ID. Computes and stores `risk_taken = (entry_price − stop_loss) × shares`.

### `close_trade()`

```python
def close_trade(
    trade_id:    int,
    exit_price:  float,
    exit_reason: str   = None,   # T1|T2|T3|STOP|MANUAL
    lesson:      str   = None,
    exit_date:   str   = None,   # YYYY-MM-DD; defaults to today
) -> dict
```

Returns:
```python
{
    'id':          int,
    'symbol':      str,
    'entry':       float,
    'exit':        float,
    'shares':      int,
    'pnl':         float,    # ₹
    'pnl_pct':     float,    # %
    'r_multiple':  float,    # None if risk_taken was 0 or NULL (pre-V3.1 trades)
    'exit_reason': str,
}
```

### `get_open_trades()`

```python
def get_open_trades() -> list[dict]
```

Returns all open trades, newest first. Each dict has all columns from the trades table.

### `get_all_trades()`

```python
def get_all_trades(limit: int = 50) -> list[dict]
```

Returns the last N trades (open + closed), newest first.

### `get_stats()`

```python
def get_stats() -> dict
```

Returns aggregate statistics for all closed trades:

```python
{
    # Core P&L (original keys — always present)
    'total_trades':     int,
    'winners':          int,
    'losers':           int,
    'win_rate':         float,       # e.g. 60.0
    'win_rate_pct':     float,       # same as win_rate
    'total_pnl':        float,       # ₹
    'avg_win':          float,       # ₹
    'avg_loss':         float,       # ₹ (positive number)
    'profit_factor':    float,       # float('inf') if no losses
    'best_trade':       {'symbol': str, 'pnl': float},
    'worst_trade':      {'symbol': str, 'pnl': float},

    # R-Multiple (V3.1 — None if no trades have risk_taken recorded)
    'avg_r':            float | None,    # expectancy: mean of all R-multiples
    'avg_win_r':        float | None,
    'avg_loss_r':       float | None,
    'expectancy_r':     float | None,    # same as avg_r

    # Setup breakdown (V3.1)
    'setup_breakdown':  {
        'BREAKOUT': {
            'trades':      int,
            'wins':        int,
            'win_rate':    float,
            'expectancy_r': float | None,
        },
        ...   # one key per setup type seen in data, plus 'UNCLASSIFIED'
    },

    # Streaks (V3.1)
    'max_win_streak':   int,
    'max_loss_streak':  int,
    'current_streak':   int,    # positive = win streak, negative = loss streak

    # Drawdown (V3.1)
    'max_drawdown_pct': float,  # % of ₹3L capital

    # Monthly (V3.1)
    'monthly_pnl':      {'YYYY-MM': float, ...},
    'best_month':       (str, float) | None,    # (month_key, pnl)
    'worst_month':      (str, float) | None,
}
```

Returns a dict of zeros/Nones (not an empty dict) when there are no closed trades.

### `get_edge_analytics()`

```python
def get_edge_analytics() -> dict
```

Added V5.2. Groups closed trades by stage, pattern_name, market_regime, and sector_rank. Only groups with ≥3 trades are returned (insufficient sample otherwise).

Returns:
```python
{
    'by_stage': {
        'Stage 2': {'trades': int, 'win_rate': float, 'avg_r': float, 'profit_factor': float},
        ...
    },
    'by_pattern': {
        'VCP':          {'trades': int, 'win_rate': float, 'avg_r': float, 'profit_factor': float},
        'EMA Pullback': {...},
        ...
    },
    'by_regime': {
        'BULL':     {'trades': int, 'win_rate': float, 'avg_r': float, 'profit_factor': float},
        'SIDEWAYS': {...},
        ...
    },
    'by_sector_rank': {
        '1': {'trades': int, 'win_rate': float, 'avg_r': float, 'profit_factor': float},
        ...
    },
}
```

### `delete_trade()`

```python
def delete_trade(trade_id: int) -> None
```

Hard delete. No undo.

---

## news_sentiment.py

### `get_news_sentiment()`

```python
def get_news_sentiment(symbol: str) -> dict
```

Fetches Google News RSS for the symbol and scores headlines by keyword frequency. Negative words are weighted 2×.

Returns:
```python
{
    'symbol':    str,
    'sentiment': str,   # 'Positive' | 'Neutral' | 'Negative'
    'score':     int,   # net sentiment score (positive − 2×negative keyword hits)
    'headline_count': int,
}
```

Returns `{'symbol': ..., 'sentiment': 'Neutral', 'score': 0, 'headline_count': 0}` on fetch failure.

---

## sector_rotation.py

### `get_sector_strength()`

```python
def get_sector_strength() -> list[dict]
```

Fetches 8 Nifty sector index tickers via yfinance (1-year history), computes 1M and 3M returns, and classifies momentum.

Returns a list sorted by 1M return descending:
```python
[
    {
        'sector':  str,    # e.g. 'IT'
        'ticker':  str,    # e.g. '^CNXIT'
        'ret_1m':  float,  # 1-month return in %
        'ret_3m':  float,  # 3-month return in %
        'signal':  str,    # '↑↑' | '↑' | '→' | '↓' | '↓↓'
    },
    ...
]
```

Returns `[]` on fetch failure. All 8 sectors: IT, Bank, Auto, Pharma, Energy, FMCG, Metal, Realty.

---

## eod_report.py

### `get_eod_data()`

```python
def get_eod_data() -> dict
```

Returns:
```python
{
    'date':      str,
    'nifty':     {'close': float, 'day_chg': float} | None,
    'vix':       float | None,
    'positions': [
        {
            'id':           int,
            'symbol':       str,
            'entry':        float,
            'stop':         float,
            'target_1':     float | None,
            'shares':       int,
            'close':        float,
            'mtm_pnl':      float,   # ₹ unrealised P&L
            'mtm_pct':      float,   # %
            'pct_to_stop':  float,   # % distance to stop (negative if breached)
            'pct_to_t1':    float,   # % distance to T1
            'near_stop':    bool,    # pct_to_stop < 5%
            'near_target':  bool,    # pct_to_t1 < 3%
            'setup_type':   str | None,
        },
        ...
    ],
    'total_mtm':     float,
    'top_gainers':   [{'symbol': str, 'close': float, 'day_chg': float}, ...],   # top 3
    'top_losers':    [{'symbol': str, 'close': float, 'day_chg': float}, ...],   # worst 3
    'all_time':      dict,   # same structure as journal.get_stats()
}
```

### `format_eod_html()`

```python
def format_eod_html(data: dict) -> str
```

Returns fully rendered HTML email body. Pass the result of `get_eod_data()`.

### `print_eod_report()`

```python
def print_eod_report() -> None
```

Standalone: calls `get_eod_data()` and prints plain-text report to stdout.

---

## entry_report.py

### `get_entry_confirmation()`

```python
def get_entry_confirmation(open_trades: list = None) -> dict
```

Fetches live intraday price for every qualifying opportunity and classifies each
into one of five action groups. All opportunities from the full UNIVERSE are
evaluated (no top-N cap).

Returns:
```python
{
    'generated_at':   str,
    'nifty_now':      {'price': float, 'chg_from_prev_close': float} | None,

    # Grouped opportunities — action-driven
    'groups': {
        'entry_ready': list[dict],   # IN ZONE, price <= T1 → enter now
        'expired':     list[dict],   # IN ZONE but price > T1 → plan stale
        'wait':        list[dict],   # CHASING — above zone (capped at ENTRY_REPORT_MAX_WAIT)
        'watch':       list[dict],   # NOT YET — below zone (capped at ENTRY_REPORT_MAX_WATCH)
        'skip':        list[dict],   # gap-down or data error
    },

    # Each opportunity dict contains:
    # symbol, score, setup_type, zone_low, zone_high, current_price,
    # verdict ('IN ZONE'|'CHASING'|'NOT YET'|'SKIP'|'DATA_ERR'),
    # pct_deviation, rr_ratio, confidence_pct, stop, target_1, target_2,
    # expected_holding_days, why_narrative, plan_expired (bool), action_group (str)

    # Universe statistics (raw counts before display caps)
    'stats': {
        'universe_scanned': int,   # total stocks in UNIVERSE
        'qualified':        int,   # passed opportunity_finder MIN_SCORE
        'entry_ready':      int,
        'expired':          int,
        'wait':             int,
        'watch':            int,
        'skip':             int,
    },

    'new_slots':      int,          # MAX_POSITIONS − open_count
    'today_best':     dict | None,  # highest-score entry_ready opp

    'open_alerts':    [
        {'symbol': str, 'entry': float, 'current': float,
         'chg_pct': float, 'since_close': float | None, 'flag': str},
        ...
    ],

    'overall_signal': str,   # 'GO' | 'CAUTIOUS' | 'NO_GO'
    'sizing_pct':     int,   # 0 | 50 | 75 | 100
    'reasons':        list[str],
    'best_score':     int,
    'market':         dict,  # get_market_decision() snapshot
    'drawdown':       dict,  # get_drawdown_stats() snapshot

    # Backward compatibility — flat list of all displayed opps
    'opportunities':  list[dict],
}
```

### `format_entry_html()`

```python
def format_entry_html(data: dict) -> str
```

Returns fully rendered HTML email body. Pass the result of `get_entry_confirmation()`.

### `print_entry_report()`

```python
def print_entry_report() -> None
```

Standalone: calls `get_entry_confirmation()` and prints plain-text report to stdout.

---

## patterns/ package

### `detect_all_patterns()`

```python
from patterns import detect_all_patterns

def detect_all_patterns(df: pd.DataFrame) -> tuple[PatternResult | None, list[PatternResult]]
```

Runs all registered detectors on the OHLCV DataFrame. Returns `(primary, supporting)` where `primary` is the highest-quality detected pattern (or `None` if none detected), and `supporting` is a list of secondary patterns.

### `PatternResult` dataclass

```python
from patterns.base import PatternResult

@dataclass
class PatternResult:
    name:           str      # Pattern name e.g. 'VCP', 'EMA Pullback'
    detected:       bool
    quality_pct:    int      # 0–100 quality score (independent from screener score)
    signal_bullets: list     # e.g. ['3 contracting swings', 'Volume dry-up confirmed']
    entry_pivot:    float    # Suggested entry price or 0.0 if none
    stop_ref:       float    # Reference stop price or 0.0 if none
    stage:          str      # Weinstein stage string or ''
```

**Important:** Always use `.name` (lowercase, instance field). `.NAME` is a class constant on `BasePattern`, not on `PatternResult` instances.

---

## risk.py

Pure math functions. No I/O.

### `atr_stop()`

```python
def atr_stop(entry: float, atr: float, multiplier: float = 1.5) -> float
```

Returns stop price: `entry − (atr × multiplier)`.

### `support_stop()`

```python
def support_stop(entry: float, recent_low: float, buffer_pct: float = 0.005) -> float
```

Returns stop price: `recent_low × (1 − 0.005)`.

### `entry_zone()`

```python
def entry_zone(price: float, atr: float, ema21: float = None) -> tuple[float, float]
```

Returns `(zone_low, zone_high)`. Place a limit order anywhere in this range.

### `position_size()`

```python
def position_size(capital: float, risk_pct: float, entry: float, stop: float) -> int
```

Returns number of shares: `floor((capital × risk_pct / 100) / (entry − stop))`.

### `trade_targets()`

```python
def trade_targets(entry: float, stop: float) -> dict
```

Returns:
```python
{
    'risk_per_share': float,
    't1': float,    # 1.5R
    't2': float,    # 2.5R
    't3': float,    # 4.0R
    'rr_t1': float,
    'rr_t2': float,
    'rr_t3': float,
}
```

---

## decision_engine.py

### `get_market_decision()`

```python
def get_market_decision() -> dict
```

Returns:
```python
{
    'regime':              str,    # BULL|SIDEWAYS|BEAR|UNKNOWN
    'regime_score':        int,    # 0–4
    'regime_signals':      list[str],
    'nifty_price':         float,
    'ema200':              float,
    'ema21':               float,
    'max_capital':         float,  # ₹ max to deploy today
    'max_positions':       int,
    'max_risk_per_trade':  float,  # ₹
    'reasons':             list[str],
    'vix':                 float | None,
    'vix_signal':          str,
}
```

### `get_capital_allocation()`

```python
def get_capital_allocation(open_trades: list) -> dict
```

Returns:
```python
{
    'total_capital':       float,
    'deployed':            float,
    'cash_available':      float,
    'cash_pct':            float,
    'open_risk':           float,
    'open_risk_pct':       float,
    'position_count':      int,
    'slots_available':     int,
    'max_new_positions':   int,
    'max_risk_per_trade':  float,
}
```

### `get_portfolio_health()`

```python
def get_portfolio_health(open_trades: list) -> dict
```

Returns:
```python
{
    'diversification_score': int,         # 0–100
    'portfolio_heat':        str,         # COOL|WARM|HOT
    'cash_pct':              float,
    'open_risk_pct':         float,
    'sector_concentration':  str,
    'sector_allocation':     dict[str, int],
    'correlation_warning':   str | None,
}
```

### `print_portfolio_panel()`

```python
def print_portfolio_panel(health: dict) -> None
```

Prints the Section 7 dashboard to stdout. Lazily imports `journal.get_stats()` and Nifty benchmark data internally. Wraps all network calls in try/except — if data is unavailable, the existing health panel is still printed.

---

## drawdown.py

### `get_drawdown_stats()`

```python
def get_drawdown_stats() -> dict
```

Returns:
```python
{
    'current_equity':    float,   # ₹ total P&L from all closed trades
    'peak_equity':       float,   # highest equity ever reached
    'drawdown_abs':      float,   # ₹ from peak
    'drawdown_pct':      float,   # % from peak
    'alert_level':       str,     # NORMAL|CAUTION|DANGER|STOP_TRADING
    'size_multiplier':   float,   # 1.0|0.75|0.5|0.0
    'effective_risk':    float,   # ₹ max risk per trade today
}
```

---

## regime.py

### `get_regime()`

```python
def get_regime() -> dict
```

Returns:
```python
{
    'regime':        str,     # BULL|SIDEWAYS|BEAR
    'score':         int,     # 0–4 (signals aligned)
    'signals':       list[str],
    'nifty_price':   float,
    'ema200':        float,
    'ema21':         float,
}
```

---

## technical.py

All functions are pure: take a DataFrame with OHLCV columns (`Open`, `High`, `Low`, `Close`, `Volume`), return the same DataFrame with new indicator columns added.

```python
def add_ema(df, period: int) -> pd.DataFrame
# Adds column: f'EMA{period}'

def add_rsi(df, period: int = 14) -> pd.DataFrame
# Adds column: 'RSI'

def add_atr(df, period: int = 14) -> pd.DataFrame
# Adds column: 'ATR'

def add_macd(df, fast=12, slow=26, signal=9) -> pd.DataFrame
# Adds columns: 'MACD', 'MACD_Signal', 'MACD_Hist'

def add_bollinger(df, period=20, std=2.0) -> pd.DataFrame
# Adds columns: 'BB_Upper', 'BB_Lower', 'BB_Mid', 'BB_Pct'

def add_adx(df, period: int = 14) -> pd.DataFrame
# Adds column: 'ADX'

def add_vwap(df) -> pd.DataFrame
# Adds column: 'VWAP'
```

---

## pretrade_check.py

### `run_pretrade_check()`

```python
def run_pretrade_check(symbol: str) -> dict
```

Returns:
```python
{
    'symbol':          str,
    'overall':         str,     # GO|NO_GO|REVIEW
    'checks': [
        {
            'name':   str,
            'result': str,      # PASS|FAIL|WARN
            'detail': str,
        },
        ...   # 6 checks
    ],
}
```

---

## exit_signals.py

### `run_exit_signals()`

```python
def run_exit_signals() -> list[dict]
```

Returns one dict per open trade:
```python
{
    'trade_id':  int,
    'symbol':    str,
    'verdict':   str,     # EXIT_NOW|WATCH|HOLD
    'reason':    str,
    'entry':     float,
    'stop':      float,
    'current':   float,
    'pnl_pct':   float,
}
```

---

## weekly_review.py

### `print_weekly_review()`

```python
def print_weekly_review() -> None
```

Prints the full weekly review to stdout. Only intended to be run on Saturday/Sunday — includes a regime warning if run on a weekday.

No return value. All data is fetched and computed internally.

---

## notify.py

### `send_telegram()`

```python
def send_telegram(message: str) -> None
```

Sends a message to `CHAT_ID` via Telegram bot. Raises on network or auth failure.

### `send_email()`

```python
def send_email(subject: str, html_body: str) -> bool
```

Sends an HTML email via Mailjet SMTP. Returns `True` on success, `False` on failure. Subject and HTML body are passed as arguments; sender/recipient come from `credentials.py`.

### Constants

```python
HOLDINGS: list[str]   # Long-term portfolio tickers — used by holdings_advisor.py
BOT_TOKEN:  str       # from credentials.py
CHAT_ID:    str       # from credentials.py
SMTP_USER:  str       # Mailjet API key
SMTP_PASS:  str       # Mailjet secret key
EMAIL_FROM: str       # validated sender address
EMAIL_TO:   str       # recipient address
```
