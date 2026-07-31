# Database Reference

The journal database lives at `~/swing_screener_journal.db` (SQLite). It is created automatically on first use. Schema migrations run on every launch — never delete the database to reset it; use `journal_cli.py delete` to remove individual trades.

---

## Table: scan_snapshots

Added in v5.7 (Phase 1 snapshot infrastructure). The authoritative store of all scanner output — one row per symbol per scan run.

**Single Source of Truth:** all modules (`pretrade_check`, `holdings_advisor`, `dashboard`, `entry_report`) read from this table instead of independently re-downloading 80 days of OHLCV and recalculating indicators.

### Freshness Policy (import from `snapshot.py`, never hardcode)

| Constant | Value | Meaning |
|---|---|---|
| `FRESH_THRESHOLD_HRS` | 2h | Use snapshot directly |
| `STALE_THRESHOLD_HRS` | 6h | > 6h: scheduler missed a run |
| (2–6h) | — | Warning: usable but stale-ish |

### Schema

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER PK | Auto-increment |
| `symbol` | TEXT | NSE ticker (uppercase) |
| `scan_time` | TEXT | ISO8601 of the scan run |
| `data_timestamp` | TEXT | Date of the last completed candle |
| **OHLCV** | | Last completed candle |
| `open` | REAL | |
| `high` | REAL | |
| `low` | REAL | |
| `close` | REAL | |
| `volume` | INTEGER | |
| **Indicators** | | Calculated by `opportunity_finder._compute_indicators()` — authoritative |
| `ema21` | REAL | EMA(21) of close |
| `ema50` | REAL | EMA(50) of close |
| `ema200` | REAL | EMA(200) — NULL for stocks with <200 days history |
| `rsi` | REAL | RSI(14) |
| `adx` | REAL | ADX(14) — Wilder formula with DM cross-filter (v3+) |
| `atr` | REAL | ATR(14) — rolling mean of True Range |
| `volume_ratio` | REAL | 3-day avg vol / 20-day avg vol |
| `stoch_k` | REAL | Stochastic %K |
| `stoch_d` | REAL | Stochastic %D |
| `ret_1m` | REAL | 1-month return % |
| `rs_pos` | INTEGER | 1 = outperforming Nifty 1M return, 0 = not |
| **Entry Levels** | | Calculated by `opportunity_finder` target engine |
| `entry_zone_low` | REAL | |
| `entry_zone_high` | REAL | |
| `stop` | REAL | |
| `target_1` | REAL | T1 |
| `target_2` | REAL | T2 |
| `target_3` | REAL | T3 |
| `risk_per_unit` | REAL | ₹ risk per share |
| `rr_ratio` | REAL | Overall R:R |
| `rr_t1` | REAL | R:R to T1 |
| `rr_t2` | REAL | R:R to T2 |
| `support` | REAL | Key support level |
| `resistance` | REAL | Key resistance level |
| **Scoring** | | |
| `score` | INTEGER | 0–100 composite screener score |
| `confidence` | INTEGER | 0–100 confidence % |
| `setup_type` | TEXT | e.g. "Momentum Breakout" |
| `recommendation` | TEXT | `ENTRY_READY` / `WATCH` / `WAIT` / `SKIP` |
| `risk_level` | TEXT | `Low` / `Medium` / `High` |
| `expected_holding` | TEXT | e.g. "5–10 days" |
| `score_ema` | INTEGER | EMA component (max 25) |
| `score_rsi` | INTEGER | RSI component (max 20) |
| `score_vol` | INTEGER | Volume component (max 20) |
| `score_adx` | INTEGER | ADX component (max 20) |
| `score_rs` | INTEGER | RS component (max 15) |
| **Market Context** | | |
| `market_regime` | TEXT | `BULL` / `SIDEWAYS` / `BEAR` / `UNKNOWN` — stored at scan time |
| `nifty_ret_1m` | REAL | Nifty 1M return at scan time |
| **Metadata** | | |
| `sector` | TEXT | From `config.SECTOR_MAP` |
| `listing_date` | TEXT | First candle date (proxy for IPO listing date) |
| `ipo_age_days` | INTEGER | Days between first and last candle in 80d window |
| `strategy_version` | TEXT | e.g. `v5.4` |
| `indicator_version` | TEXT | e.g. `v3` — bump when EMA/RSI/ADX formula changes |
| `score_version` | TEXT | e.g. `v5` — bump when scoring weights change |
| `provider` | TEXT | `yfinance` |
| `snapshot_created_at` | TEXT | Wall-clock time row was written |
| `snapshot_status` | TEXT | `ok` / `partial` / `error` |
| `details_json` | TEXT | JSON blob: `why_narrative`, `why_fail`, `close_30d`, `patterns`, `candlestick_patterns`, `position_size`, `position_value` |

**Unique constraint:** `UNIQUE(symbol, scan_time)` — `INSERT OR REPLACE` handles re-runs idempotently.

**Indexes:** `idx_snap_symbol`, `idx_snap_scantime`, `idx_snap_score`, `idx_snap_sym_time`

### Key Functions (`snapshot.py`)

```python
write_batch(rows)           # write list of opportunity dicts in one transaction
write_snapshot(row)         # write single row (uses _write_one internally)
get_latest(symbol)          # most recent row for symbol → dict or None
get_all_latest()            # all rows from most recent scan → list[dict]
get_latest_scan()           # scan metadata: scan_time, symbol_count, top_score, freshness
snapshot_freshness(ts)      # (label, is_stale) — label: "fresh"|"warning"|"stale"
is_snapshot_stale(symbol)   # bool
purge_old(keep_days=7)      # delete rows older than keep_days
```

---

## Table: trades


### Schema

| Column | Type | Nullable | Description |
|---|---|---|---|
| `id` | INTEGER | NOT NULL | Auto-increment primary key |
| `symbol` | TEXT | NOT NULL | NSE ticker, uppercase (e.g. `AZAD`) |
| `entry_date` | TEXT | NOT NULL | ISO date `YYYY-MM-DD` |
| `entry_price` | REAL | NOT NULL | Price at which trade was entered |
| `stop_loss` | REAL | NOT NULL | Stop loss price at entry |
| `target_1` | REAL | NULL | Target 1 price (1.5R) |
| `target_2` | REAL | NULL | Target 2 price (2.5R) |
| `target_3` | REAL | NULL | Target 3 price (4R) / trail start |
| `shares` | INTEGER | NOT NULL | Number of shares |
| `sector` | TEXT | NULL | Sector name (free text) |
| `setup_notes` | TEXT | NULL | Setup description at entry |
| `score` | INTEGER | NULL | Screener score at entry time |
| `exit_date` | TEXT | NULL | ISO date `YYYY-MM-DD`, set on close |
| `exit_price` | REAL | NULL | Price at which trade was closed |
| `exit_reason` | TEXT | NULL | `T1 \| T2 \| T3 \| STOP \| MANUAL` |
| `pnl` | REAL | NULL | Net P&L in ₹ = `(exit − entry) × shares` |
| `pnl_pct` | REAL | NULL | P&L as % = `(exit / entry − 1) × 100` |
| `lesson` | TEXT | NULL | Post-trade lesson (free text) |
| `status` | TEXT | NOT NULL | `OPEN \| CLOSED` |
| `setup_type` | TEXT | NULL | Added V3.1: `BREAKOUT \| PULLBACK \| MOMENTUM \| REVERSAL \| MEAN_REVERSION \| OTHER` |
| `risk_taken` | REAL | NULL | Added V3.1: `(entry_price − stop_loss) × shares` in ₹ |
| `r_multiple` | REAL | NULL | Added V3.1: `pnl / risk_taken`, computed on close |
| `stage` | TEXT | NULL | Added V5.2: Weinstein stage at entry e.g. `Stage 2` |
| `pattern_name` | TEXT | NULL | Added V5.2: detected chart pattern e.g. `VCP`, `EMA Pullback` |
| `market_regime` | TEXT | NULL | Added V5.2: Nifty regime at entry — `BULL \| SIDEWAYS \| BEAR` |
| `sector_rank` | TEXT | NULL | Added V5.2: candidate's rank within its sector e.g. `IT 2/8` |

### Status lifecycle

```
          add_trade()
              │
              ▼
           status = 'OPEN'
              │
              │  close_trade()
              ▼
           status = 'CLOSED'
              │
              │  pnl, pnl_pct, r_multiple computed and stored
              ▼
           (terminal — no further state changes)
```

### Computed columns (derived, not stored)

These are always recalculated from raw columns — they are never stored independently:

- **Risk per share**: `entry_price − stop_loss`
- **R at T1**: `(target_1 − entry_price) / (entry_price − stop_loss)`
- **Win/loss**: `pnl > 0 → win`, `pnl ≤ 0 → loss`

---

## Migration

The database migrates automatically on every `_init_db()` call. The migration function:

```python
def _migrate_db(conn):
    existing = {row[1] for row in conn.execute("PRAGMA table_info(trades)")}
    additions = [
        ('setup_type',    'TEXT'),
        ('risk_taken',    'REAL'),
        ('r_multiple',    'REAL'),
        ('stage',         'TEXT'),   # V5.2
        ('pattern_name',  'TEXT'),   # V5.2
        ('market_regime', 'TEXT'),   # V5.2
        ('sector_rank',   'TEXT'),   # V5.2
    ]
    for col, col_type in additions:
        if col not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN " + col + " " + col_type)
    conn.commit()
```

This is idempotent: running it 100 times on a fully migrated database has no effect. New columns are added with `NULL` for all existing rows — old trades retain all their original data.

**Rule for future migrations:** Always use `ALTER TABLE ADD COLUMN` with the `_migrate_db()` pattern. Never `DROP COLUMN`, never `DROP TABLE`, never `CREATE TABLE` as a replacement. Every migration must be additive and non-destructive.

---

## Queries Used Internally

### Open trades (exit_signals.py, pretrade_check.py, morning_brief.py)

```sql
SELECT * FROM trades WHERE status='OPEN' ORDER BY entry_date DESC
```

### Closed trades for analytics (get_stats)

```sql
SELECT pnl, pnl_pct, symbol, risk_taken, r_multiple, setup_type, exit_date
FROM trades
WHERE status='CLOSED'
ORDER BY exit_date ASC
```

### Current FY trades for tax estimate (weekly_review.py)

```sql
SELECT pnl FROM trades
WHERE status='CLOSED'
AND exit_date >= ?     -- FY start: April 1 of current or previous year
ORDER BY exit_date ASC
```

---

## SQLite Pragmas

The database uses `conn.row_factory = sqlite3.Row` so all queries return named-column rows accessible as `row['column_name']` or as a dict via `dict(row)`.

No WAL mode, no foreign keys, no indexes beyond the primary key. The journal is a single-user, low-write database — these optimisations are unnecessary.

---

## Backup

The database is a single file. To back it up:

```bash
cp ~/swing_screener_journal.db ~/swing_screener_journal_backup_$(date +%Y%m%d).db
```

Do this before any schema changes or experiments. The migration is safe, but a backup costs nothing.

---

## Direct Inspection

To inspect the database directly with SQLite CLI:

```bash
sqlite3 ~/swing_screener_journal.db

# All trades
sqlite3 ~/swing_screener_journal.db "SELECT id, symbol, status, pnl, r_multiple FROM trades"

# Open trades only
sqlite3 ~/swing_screener_journal.db "SELECT * FROM trades WHERE status='OPEN'"

# Schema
sqlite3 ~/swing_screener_journal.db ".schema trades"

# Column list
sqlite3 ~/swing_screener_journal.db "PRAGMA table_info(trades)"
```
