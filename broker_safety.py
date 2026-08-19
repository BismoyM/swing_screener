# ─────────────────────────────────────────────────────────────
# broker_safety.py — Pre-order Safety Layer
#
# All 13 safety checks must pass before any live or paper order.
# Kill switch, daily risk limits, and execution mode resolution
# are all managed here.
#
# Architecture tier: DATA (no scoring, no indicators)
# Imported by: broker.py, paper_scheduler.py, dashboard.py
#
# Execution modes (set via EXECUTION_MODE env var — never hardcode):
#   paper     → virtual simulation only
#   semi_auto → orders queued for manual dashboard approval
#   live      → orders sent directly to broker
#
# Usage:
#   from broker_safety import BrokerSafetyLayer, KillSwitch, DailyRiskLimits
#   ok, failures = BrokerSafetyLayer.validate_order(req, portfolio)
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import os
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from broker import OrderRequest

__all__ = [
    "get_execution_mode",
    "EXECUTION_MODES",
    "DAILY_LOSS_LIMIT_PCT",
    "MAX_CONSECUTIVE_LOSSES",
    "INVOLUNTARY_EXIT_REASONS",
    "KillSwitch",
    "DailyRiskLimits",
    "BrokerSafetyLayer",
]

# ── Configuration ──────────────────────────────────────────────────────────────

EXECUTION_MODES = {"paper", "semi_auto", "live"}
DAILY_LOSS_LIMIT_PCT: float = 2.0    # Halt if daily P&L < -2% of starting capital
MAX_CONSECUTIVE_LOSSES: int = 3      # Pause after N straight losing trades

# Involuntary / system-driven exits that must NOT count toward the consecutive-loss
# streak. A REGIME exit is a market-wide "flatten to cash on a bear-regime flip",
# not a strategy stock-pick loss — so a single bear-day flush that books several
# exits at once should not spuriously trip the consecutive-loss pause guard.
INVOLUNTARY_EXIT_REASONS = {"REGIME"}

# NSE market hours (IST, 24-hour)
_MARKET_OPEN  = time(9, 15)
_MARKET_CLOSE = time(15, 30)

# NSE holidays 2025 (add new ones each year)
_NSE_HOLIDAYS_2025 = {
    date(2025, 1, 26),   # Republic Day
    date(2025, 3, 14),   # Holi
    date(2025, 4, 14),   # Dr. Ambedkar Jayanti
    date(2025, 4, 18),   # Good Friday
    date(2025, 5, 1),    # Maharashtra Day
    date(2025, 8, 15),   # Independence Day
    date(2025, 10, 2),   # Gandhi Jayanti
    date(2025, 10, 24),  # Dussehra
    date(2025, 11, 5),   # Diwali Laxmi Puja
    date(2025, 11, 14),  # Gurunanak Jayanti
    date(2025, 12, 25),  # Christmas
}

# NSE holidays 2026
_NSE_HOLIDAYS_2026 = {
    date(2026, 1, 26),   # Republic Day
    date(2026, 3, 3),    # Holi (Dhuleti)
    date(2026, 4, 3),    # Good Friday
    date(2026, 4, 14),   # Dr. Ambedkar Jayanti
    date(2026, 5, 1),    # Maharashtra Day
    date(2026, 8, 15),   # Independence Day
    date(2026, 10, 2),   # Gandhi Jayanti
    date(2026, 11, 14),  # Gurunanak Jayanti
    date(2026, 12, 25),  # Christmas
}

_NSE_HOLIDAYS = _NSE_HOLIDAYS_2025 | _NSE_HOLIDAYS_2026


# ── Execution Mode Resolution ──────────────────────────────────────────────────

def get_execution_mode() -> str:
    """
    Resolve execution mode — env var wins, credentials.py is fallback.

    Priority:
      1. EXECUTION_MODE environment variable
      2. credentials.py EXECUTION_MODE attribute
      3. Default: 'paper'

    Set at deploy time, never hard-coded in source:
      EXECUTION_MODE=paper    python3 paper_scheduler.py scan
      EXECUTION_MODE=semi_auto streamlit run dashboard.py
    """
    env_mode = os.environ.get("EXECUTION_MODE", "").lower().strip()
    if env_mode in EXECUTION_MODES:
        return env_mode
    try:
        import credentials
        cred_mode = getattr(credentials, "EXECUTION_MODE", "paper")
        if isinstance(cred_mode, str) and cred_mode.lower().strip() in EXECUTION_MODES:
            return cred_mode.lower().strip()
    except ImportError:
        pass
    return "paper"


# ── Kill Switch ────────────────────────────────────────────────────────────────

class KillSwitch:
    """
    Emergency stop for the trading engine.

    When active:
      - No new BUY orders are placed (paper or live)
      - Position monitor still runs (stops are still watched)
      - Optionally close all open positions immediately

    State persists in paper_settings DB (survives restarts).
    """

    @staticmethod
    def _write(active: bool, reason: str = "") -> None:
        from paper_engine import _connect
        conn = _connect()
        try:
            ts = datetime.now().isoformat()
            for key, val in [
                ("kill_switch_active", "1" if active else "0"),
                ("kill_switch_reason", reason),
                ("kill_switch_ts", ts),
            ]:
                conn.execute(
                    "INSERT OR REPLACE INTO paper_settings (key, value, updated_at) "
                    "VALUES (?, ?, datetime('now','localtime'))",
                    (key, val),
                )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def activate(reason: str = "Manual activation via dashboard") -> None:
        """Block all new BUY orders immediately."""
        KillSwitch._write(True, reason)

    @staticmethod
    def deactivate() -> None:
        """Resume normal operation."""
        KillSwitch._write(False, "")

    @staticmethod
    def is_active() -> bool:
        """Returns True if kill switch is engaged."""
        try:
            from paper_engine import _connect
            conn = _connect()
            try:
                row = conn.execute(
                    "SELECT value FROM paper_settings WHERE key='kill_switch_active'"
                ).fetchone()
                return bool(row and row[0] == "1")
            finally:
                conn.close()
        except Exception:
            return False  # Fail open — don't block if DB is unavailable

    @staticmethod
    def get_status() -> Dict:
        """Return full kill switch state dict."""
        try:
            from paper_engine import _connect
            conn = _connect()
            try:
                rows = conn.execute(
                    "SELECT key, value FROM paper_settings WHERE key LIKE 'kill_switch%'"
                ).fetchall()
                data = {r[0]: r[1] for r in rows}
                return {
                    "active":    data.get("kill_switch_active", "0") == "1",
                    "reason":    data.get("kill_switch_reason", ""),
                    "timestamp": data.get("kill_switch_ts", ""),
                }
            finally:
                conn.close()
        except Exception:
            return {"active": False, "reason": "", "timestamp": ""}


# ── Daily Risk Limits ──────────────────────────────────────────────────────────

class DailyRiskLimits:
    """
    Track daily P&L and consecutive losses.

    If daily loss exceeds DAILY_LOSS_LIMIT_PCT (2%), halt new buys.
    If consecutive losses reach MAX_CONSECUTIVE_LOSSES (3), pause.

    State computed live from paper_engine DB — no separate storage needed.
    """

    @staticmethod
    def get_daily_pnl() -> float:
        """
        Net P&L for today from closed exits.
        Positive = profit, negative = loss.
        """
        try:
            from paper_engine import _connect
            conn = _connect()
            try:
                today = date.today().isoformat()
                row = conn.execute(
                    "SELECT COALESCE(SUM(net_pnl), 0) FROM exits WHERE exit_date=?",
                    (today,)
                ).fetchone()
                return float(row[0]) if row else 0.0
            finally:
                conn.close()
        except Exception:
            return 0.0

    @staticmethod
    def get_daily_pnl_pct(starting_capital: float = 1_000_000.0) -> float:
        """Daily P&L as percentage of starting capital."""
        pnl = DailyRiskLimits.get_daily_pnl()
        if starting_capital <= 0:
            return 0.0
        return round(pnl / starting_capital * 100, 2)

    @staticmethod
    def _count_consecutive_losses(rows) -> int:
        """
        Pure counting logic for the consecutive-loss streak.

        `rows` is an iterable of (net_pnl, exit_reason) ordered most-recent-first.
        Involuntary exits (INVOLUNTARY_EXIT_REASONS, e.g. a REGIME flatten-to-cash)
        are skipped transparently — they neither add to nor reset the streak, since
        they are risk-management actions rather than strategy stock-pick outcomes.
        Counting continues until a genuine strategy winner (net_pnl >= 0) breaks it.
        """
        count = 0
        for net_pnl, exit_reason in rows:
            if (exit_reason or "").strip().upper() in INVOLUNTARY_EXIT_REASONS:
                continue
            if net_pnl is not None and net_pnl < 0:
                count += 1
            else:
                break
        return count

    @staticmethod
    def get_consecutive_losses() -> int:
        """
        Count consecutive genuine losing trades from the most recent exit backwards.

        Stops counting as soon as a strategy winner is found. Involuntary REGIME
        (bear-regime flatten) exits are excluded — see _count_consecutive_losses.
        """
        try:
            from paper_engine import _connect
            conn = _connect()
            try:
                rows = conn.execute(
                    "SELECT net_pnl, exit_reason FROM exits "
                    "ORDER BY created_at DESC LIMIT 20"
                ).fetchall()
                return DailyRiskLimits._count_consecutive_losses(rows)
            finally:
                conn.close()
        except Exception:
            return 0

    @staticmethod
    def check_limits(starting_capital: float = 1_000_000.0) -> Tuple[bool, List[str]]:
        """
        Check all daily risk limits.
        Returns (within_limits: bool, triggered_rules: List[str])
        """
        triggered = []

        daily_pnl_pct = DailyRiskLimits.get_daily_pnl_pct(starting_capital)
        if daily_pnl_pct <= -DAILY_LOSS_LIMIT_PCT:
            triggered.append(
                f"Daily loss limit hit: {daily_pnl_pct:.1f}% ≤ -{DAILY_LOSS_LIMIT_PCT}% — "
                f"no new buys until tomorrow"
            )

        consec = DailyRiskLimits.get_consecutive_losses()
        if consec >= MAX_CONSECUTIVE_LOSSES:
            triggered.append(
                f"{consec} consecutive losses — pause until tomorrow"
            )

        return len(triggered) == 0, triggered

    @staticmethod
    def get_summary(starting_capital: float = 1_000_000.0) -> Dict:
        """Return a full summary dict for dashboard display."""
        pnl       = DailyRiskLimits.get_daily_pnl()
        pnl_pct   = DailyRiskLimits.get_daily_pnl_pct(starting_capital)
        consec    = DailyRiskLimits.get_consecutive_losses()
        ok, rules = DailyRiskLimits.check_limits(starting_capital)
        return {
            "daily_pnl":          pnl,
            "daily_pnl_pct":      pnl_pct,
            "consecutive_losses": consec,
            "within_limits":      ok,
            "triggered_rules":    rules,
            "daily_loss_limit":   DAILY_LOSS_LIMIT_PCT,
            "max_consec_losses":  MAX_CONSECUTIVE_LOSSES,
        }


# ── Broker Safety Layer ────────────────────────────────────────────────────────

class BrokerSafetyLayer:
    """
    Pre-order gate — all checks must pass before any order is placed.

    Checks (in priority order):
      1.  Kill switch active?
      2.  Market open? (NSE 9:15–15:30 IST, Mon-Fri)
      3.  Valid trading day? (not a holiday)
      4.  Daily loss limit hit?
      5.  Consecutive losses limit hit?
      6.  Cash available?
      7.  Position limit reached?
      8.  Duplicate position?
      9.  Sector exposure OK?
      10. Order size valid? (shares > 0, price > 0)
      11. Token valid? (broker connected)
      12. Symbol tradable? (basic sanity check)
      13. Freeze quantity OK? (NSE circuit limit — position value guard)
    """

    @staticmethod
    def validate_order(
        req: "OrderRequest",
        portfolio: Dict,
        broker_mode: str = "paper",
        skip_market_hours: bool = False,
    ) -> Tuple[bool, List[str]]:
        """
        Run all 13 safety checks.

        Args:
            req: The OrderRequest to validate
            portfolio: Current portfolio state (from get_portfolio_state())
            broker_mode: 'paper' | 'semi_auto' | 'live'
            skip_market_hours: True in tests / dry-run mode

        Returns:
            (all_passed: bool, failures: List[str])
        """
        failures: List[str] = []

        # ── 1. Kill Switch ────────────────────────────────────────────────────
        if KillSwitch.is_active():
            ks = KillSwitch.get_status()
            failures.append(
                f"🛑 Kill switch ACTIVE — {ks.get('reason', 'No new orders allowed')}"
            )
            # Kill switch is fatal — don't check anything else
            return False, failures

        # ── 2. Market Open ────────────────────────────────────────────────────
        if not skip_market_hours and broker_mode == "live":
            now = datetime.now().time()
            if not (_MARKET_OPEN <= now <= _MARKET_CLOSE):
                failures.append(
                    f"Market closed — NSE hours 9:15–15:30 IST (now {now.strftime('%H:%M')})"
                )

        # ── 3. Valid Trading Day ──────────────────────────────────────────────
        if not skip_market_hours and broker_mode == "live":
            today = date.today()
            if today.weekday() >= 5:  # Saturday=5, Sunday=6
                failures.append(
                    f"Not a trading day — {today.strftime('%A')} is a weekend"
                )
            elif today in _NSE_HOLIDAYS:
                failures.append(
                    f"NSE holiday — {today.isoformat()} is a market holiday"
                )

        # ── 4 & 5. Daily Risk Limits ──────────────────────────────────────────
        from paper_engine import PAPER_CAPITAL
        _, risk_rules = DailyRiskLimits.check_limits(float(PAPER_CAPITAL))
        failures.extend(risk_rules)

        # ── 6. Cash Available ─────────────────────────────────────────────────
        required = round(req.entry_price * req.shares * 1.001 + 20, 2)  # +slippage+brokerage
        available_cash = portfolio.get("cash", 0)
        if available_cash < required:
            failures.append(
                f"Insufficient cash — need ₹{required:,.0f}, have ₹{available_cash:,.0f}"
            )

        # ── 7. Position Limit ─────────────────────────────────────────────────
        try:
            from paper_risk import PAPER_RULES
            max_positions = PAPER_RULES.get("max_positions", 5)
        except ImportError:
            max_positions = 5
        n_open = portfolio.get("n_positions", 0)
        if n_open >= max_positions:
            failures.append(
                f"Position limit reached — {n_open}/{max_positions} open positions"
            )

        # ── 8. Duplicate Position ─────────────────────────────────────────────
        try:
            from paper_engine import get_position_by_symbol
            existing = get_position_by_symbol(req.symbol)
            if existing:
                failures.append(
                    f"Duplicate — already holding {req.symbol} (position ID {existing['id']})"
                )
        except Exception:
            pass

        # ── 9. Sector Exposure ────────────────────────────────────────────────
        if req.sector:
            try:
                from paper_risk import get_sector_exposure, PAPER_RULES
                sector_exp = get_sector_exposure()
                current_pct = sector_exp.get(req.sector, 0.0)
                max_sector  = PAPER_RULES.get("max_sector_pct", 25.0)
                # Estimate new exposure after this trade
                total_val = max(portfolio.get("total_value", 1_000_000), 1)
                new_trade_pct = (req.entry_price * req.shares) / total_val * 100
                if current_pct + new_trade_pct > max_sector:
                    failures.append(
                        f"Sector limit — {req.sector} at {current_pct:.1f}%"
                        f" + {new_trade_pct:.1f}% new = {current_pct+new_trade_pct:.1f}%"
                        f" > {max_sector}% cap"
                    )
            except Exception:
                pass

        # ── 10. Order Size Valid ──────────────────────────────────────────────
        if req.shares <= 0:
            failures.append(f"Invalid order size — shares={req.shares} must be > 0")
        if req.entry_price <= 0:
            failures.append(f"Invalid entry price — ₹{req.entry_price}")
        if req.stop_loss <= 0 or req.stop_loss >= req.entry_price:
            failures.append(
                f"Invalid stop loss — ₹{req.stop_loss} (must be < entry ₹{req.entry_price})"
            )

        # ── 11. Token Valid (live only) ───────────────────────────────────────
        if broker_mode == "live":
            try:
                from broker_auth import TokenManager
                tm = TokenManager()
                actual_mode = get_execution_mode()
                token = tm.get(actual_mode)
                if not token:
                    failures.append(
                        f"Broker token expired or missing for '{actual_mode}' — "
                        f"run: python3 broker.py login {actual_mode}"
                    )
            except Exception as exc:
                failures.append(f"Token validation error: {exc}")

        # ── 12. Symbol Tradable + Trading Mandate ────────────────────────────
        try:
            from trading_mandate import validate_order_mandate
            mandate_ok, mandate_reason = validate_order_mandate(req.symbol, product="CNC")
            if not mandate_ok:
                failures.append(f"Mandate violation: {mandate_reason}")
        except ImportError:
            # Fallback: basic symbol check
            if not req.symbol or not req.symbol.replace("-", "").replace("&", "").isalnum():
                failures.append(f"Symbol '{req.symbol}' appears invalid")

        # ── 13. Freeze Quantity / Circuit Guard ───────────────────────────────
        # NSE has circuit limits — single order value guard (₹10L max per single order)
        order_value = req.entry_price * req.shares
        if order_value > 1_000_000:
            failures.append(
                f"Order value ₹{order_value:,.0f} exceeds ₹10,00,000 single-order cap"
            )

        all_passed = len(failures) == 0
        return all_passed, failures

    @staticmethod
    def build_confirmation_log(
        req: "OrderRequest",
        result_message: str,
        passed: bool,
        failures: Optional[List[str]] = None,
    ) -> str:
        """
        Build a human-readable trade confirmation log entry.

        Answers: "Why did the bot buy this?"
        Stored permanently in orders.reason field.
        """
        lines = [
            f"{'✅ EXECUTED' if passed else '❌ BLOCKED'} — {req.action} {req.symbol}",
            f"  Time:       {datetime.now().strftime('%H:%M:%S')}",
            f"  Price:      ₹{req.entry_price:.2f} × {req.shares} shares",
            f"  Score:      {req.score or '—'}  |  Confidence: {req.confidence or '—'}%",
        ]
        if req.atr:
            rr = round((req.target_1 - req.entry_price) / (req.entry_price - req.stop_loss), 2) \
                 if req.entry_price > req.stop_loss else None
            lines.append(f"  ATR:        {req.atr:.2f}  |  R:R: {rr or '—'}")
        if req.market_regime:
            lines.append(f"  Regime:     {req.market_regime}")
        if req.setup_type:
            lines.append(f"  Setup:      {req.setup_type}")
        if req.patterns:
            lines.append(f"  Patterns:   {', '.join(req.patterns)}")
        if req.score_components:
            sc = req.score_components
            lines.append(
                f"  Components: EMA={sc.get('ema',0)} RSI={sc.get('rsi',0)} "
                f"Vol={sc.get('vol',0)} ADX={sc.get('adx',0)} RS={sc.get('rs',0)}"
            )
        lines.append(f"  Strategy:   {req.strategy_version}")
        if req.entry_reason:
            lines.append(f"  Signal:     {req.entry_reason[:120]}")
        if not passed and failures:
            lines.append(f"  Blocked:    {'; '.join(failures[:3])}")
        lines.append(f"  Result:     {result_message}")
        return "\n".join(lines)
