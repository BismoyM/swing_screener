# ─────────────────────────────────────────────────────────────
# broker.py — Execution Interface (Broker Abstraction Layer)
#
# Decouples the trade engine from any specific execution backend.
# Today: PaperBroker. Tomorrow: ZerodhaBroker, FyersBroker, etc.
#
# To switch to live execution:
#     BrokerFactory.create(mode='zerodha')
# — no changes needed in paper_scheduler or anywhere else.
#
# Architecture tier: DATA (pure execution, no scoring logic)
#
# Usage:
#     from broker import BrokerFactory
#     broker = BrokerFactory.create()          # defaults to EXECUTION_MODE
#     result = broker.submit_buy(OrderRequest(...))
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

__all__ = [
    "EXECUTION_MODE",
    "STRATEGY_VERSION",
    "OrderRequest",
    "OrderResult",
    "BaseBroker",
    "PaperBroker",
    "SemiAutoBroker",
    "BrokerFactory",
]

# ── Execution Mode ─────────────────────────────────────────────────────────────

# Always resolved from env var → credentials.py → default 'paper'
# NEVER switch to live by changing source code — use env var at runtime:
#   EXECUTION_MODE=paper     python3 paper_scheduler.py scan
#   EXECUTION_MODE=semi_auto streamlit run dashboard.py
#   EXECUTION_MODE=live      python3 paper_scheduler.py scan
from broker_safety import get_execution_mode as _get_exec_mode  # noqa: E402
EXECUTION_MODE: str = _get_exec_mode()

# Strategy version — bump when scoring rules, confidence formula, or risk
# rules change significantly so old trades can be evaluated fairly.
STRATEGY_VERSION: str = "v2.1"   # matches opportunity_finder.py version


# ── Order Request ──────────────────────────────────────────────────────────────

@dataclass
class OrderRequest:
    """
    Fully describes a trade entry request.
    Broker-agnostic — same object sent to Paper or Live broker.
    """
    symbol:           str
    action:           str             # 'BUY' | 'SELL' | 'PARTIAL_SELL'
    shares:           int
    entry_price:      float
    stop_loss:        float
    target_1:         float
    target_2:         float
    target_3:         Optional[float] = None
    sector:           Optional[str]   = None
    score:            Optional[int]   = None
    confidence:       Optional[int]   = None
    atr:              Optional[float] = None
    market_regime:    Optional[str]   = None
    setup_type:       Optional[str]   = None
    entry_reason:     Optional[str]   = None
    signal_id:        Optional[int]   = None
    strategy_version: str             = field(default_factory=lambda: STRATEGY_VERSION)
    # ── Explainability ──────────────────────────────────────
    # All scoring component values at the moment of signal generation.
    # Stored permanently — survives strategy version changes.
    score_components: Optional[Dict]  = None   # {ema:int, rsi:int, vol:int, adx:int, rs:int}
    patterns:         Optional[List]  = None   # ['ascending_triangle', 'bullish_engulfing', ...]
    candlestick_pats: Optional[List]  = None   # from _legacy_patterns.detect_patterns()


# ── Order Result ───────────────────────────────────────────────────────────────

@dataclass
class OrderResult:
    """
    Result of a broker order submission.
    """
    success:       bool
    order_id:      Optional[int]
    symbol:        str
    action:        str
    filled_price:  float
    filled_shares: int
    position_id:   Optional[int]
    timestamp:     str
    message:       str
    net_cost:      float = 0.0
    # Execution details
    slippage_pct:  float = 0.0
    commission:    float = 0.0


# ── Base Broker Interface ──────────────────────────────────────────────────────

class BaseBroker(ABC):
    """
    Abstract execution interface.

    All broker implementations must support:
      submit_buy()     — open a new position
      submit_sell()    — close or partial-close a position
      get_positions()  — return all open positions
      get_portfolio()  — return portfolio state (cash, equity, P&L)
      get_live_price() — fetch current market price for a symbol
    """

    @abstractmethod
    def submit_buy(self, req: OrderRequest) -> OrderResult:
        """Open a new long position."""
        ...

    @abstractmethod
    def submit_sell(
        self,
        position_id: int,
        price: float,
        shares: int,
        reason: str,
        market_regime: str = None,
        partial: bool = False,
        new_stop: float = None,
    ) -> OrderResult:
        """Close (full or partial) an existing position."""
        ...

    @abstractmethod
    def get_positions(self) -> List[Dict]:
        """Return list of all open positions."""
        ...

    @abstractmethod
    def get_portfolio(self) -> Dict:
        """Return portfolio state dict (cash, equity_value, total_value, P&L)."""
        ...

    @abstractmethod
    def get_live_price(self, symbol: str) -> Optional[float]:
        """Fetch current market price for symbol. Returns None on failure."""
        ...

    @property
    @abstractmethod
    def mode(self) -> str:
        """Return the broker mode identifier ('paper', 'zerodha', etc.)."""
        ...


# ── Paper Broker ───────────────────────────────────────────────────────────────

class PaperBroker(BaseBroker):
    """
    Paper trading broker — wraps paper_engine for virtual execution.

    All orders are simulated with realistic slippage and commission.
    No real capital is at risk.
    """

    @property
    def mode(self) -> str:
        return "paper"

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        """Open a new virtual long position — safety checks run first."""
        from paper_engine import open_position, get_portfolio_state
        from broker_safety import BrokerSafetyLayer

        state = get_portfolio_state()

        # Run all 13 safety checks before committing
        passed, failures = BrokerSafetyLayer.validate_order(
            req, state, broker_mode="paper", skip_market_hours=True  # paper = always allow off-hours
        )
        if not passed:
            msg = " | ".join(failures[:2])
            BrokerSafetyLayer.build_confirmation_log(req, msg, False, failures)
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0.0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"BLOCKED — {msg}",
            )

        # Build entry_reason from explainability fields
        reason = req.entry_reason or ""
        if req.score_components:
            sc = req.score_components
            reason += (
                f" | Components: EMA {sc.get('ema',0)} RSI {sc.get('rsi',0)} "
                f"Vol {sc.get('vol',0)} ADX {sc.get('adx',0)} RS {sc.get('rs',0)}"
            )
        if req.patterns:
            reason += f" | Patterns: {', '.join(req.patterns)}"
        if req.strategy_version:
            reason += f" | Strategy {req.strategy_version}"

        pos = open_position(
            symbol=req.symbol,
            entry_price=req.entry_price,
            stop_loss=req.stop_loss,
            target_1=req.target_1,
            target_2=req.target_2,
            shares=req.shares,
            sector=req.sector,
            score=req.score,
            confidence=req.confidence,
            atr=req.atr,
            market_regime=req.market_regime,
            setup_type=req.setup_type,
            entry_reason=reason.strip(" |"),
            target_3=req.target_3,
            signal_id=req.signal_id,
        )

        if pos:
            from paper_engine import BROKERAGE_PER_ORDER, SLIPPAGE_PCT
            filled = pos.get("entry_price", req.entry_price)
            return OrderResult(
                success=True,
                order_id=pos.get("id"),
                symbol=req.symbol,
                action="BUY",
                filled_price=filled,
                filled_shares=req.shares,
                position_id=pos.get("id"),
                timestamp=datetime.now().isoformat(),
                message=f"Bought {req.shares} {req.symbol} @ ₹{filled:.2f}",
                net_cost=filled * req.shares + BROKERAGE_PER_ORDER,
                slippage_pct=SLIPPAGE_PCT * 100,
                commission=BROKERAGE_PER_ORDER,
            )

        return OrderResult(
            success=False, order_id=None,
            symbol=req.symbol, action="BUY",
            filled_price=0.0, filled_shares=0,
            position_id=None,
            timestamp=datetime.now().isoformat(),
            message="open_position returned empty result",
        )

    def submit_sell(
        self,
        position_id: int,
        price: float,
        shares: int,
        reason: str,
        market_regime: str = None,
        partial: bool = False,
        new_stop: float = None,
    ) -> OrderResult:
        """Close (full or partial) a virtual position."""
        from paper_engine import close_position, partial_close_position, get_open_positions

        # Find the position to determine symbol
        positions = get_open_positions()
        pos = next((p for p in positions if p["id"] == position_id), None)
        if not pos:
            return OrderResult(
                success=False, order_id=None,
                symbol="?", action="SELL",
                filled_price=price, filled_shares=shares,
                position_id=position_id,
                timestamp=datetime.now().isoformat(),
                message=f"Position {position_id} not found or already closed",
            )

        sym = pos["symbol"]
        if partial and shares < pos["shares_open"]:
            exit_rec = partial_close_position(
                position_id, price, shares, reason,
                update_stop=new_stop, market_regime=market_regime
            )
        else:
            exit_rec = close_position(position_id, price, reason, market_regime)

        if exit_rec:
            return OrderResult(
                success=True,
                order_id=exit_rec.get("id"),
                symbol=sym,
                action="PARTIAL_SELL" if partial else "SELL",
                filled_price=exit_rec.get("exit_price", price),
                filled_shares=exit_rec.get("shares_exited", shares),
                position_id=position_id,
                timestamp=datetime.now().isoformat(),
                message=f"{'Partial ' if partial else ''}Sold {exit_rec.get('shares_exited', shares)} "
                        f"{sym} @ ₹{exit_rec.get('exit_price', price):.2f} | "
                        f"P&L ₹{exit_rec.get('net_pnl', 0):+,.0f}",
                net_cost=exit_rec.get("commission", 0),
                commission=exit_rec.get("commission", 0),
            )

        return OrderResult(
            success=False, order_id=None,
            symbol=sym, action="SELL",
            filled_price=price, filled_shares=shares,
            position_id=position_id,
            timestamp=datetime.now().isoformat(),
            message="close_position returned empty result",
        )

    def get_positions(self) -> List[Dict]:
        from paper_engine import get_open_positions
        return get_open_positions()

    def get_portfolio(self) -> Dict:
        from paper_engine import get_portfolio_state
        return get_portfolio_state()

    def get_live_price(self, symbol: str) -> Optional[float]:
        from paper_engine import get_live_price
        return get_live_price(symbol)


# ── Placeholder stubs for future brokers ──────────────────────────────────────

class ZerodhaBroker(BaseBroker):
    """
    Zerodha Kite Connect broker.

    Setup:
      1. Create app at https://developers.kite.trade/
      2. Set ZERODHA_API_KEY, ZERODHA_API_SECRET, ZERODHA_TOTP_KEY in credentials.py
      3. First login: open login URL in browser, copy request_token, run:
             python3 broker.py login zerodha <request_token>
      4. After that, daily auto-renewal works via TOTP.

    Order type: CNC (delivery) for swing trades.
    """

    def __init__(self):
        self._kite = None

    def _get_kite(self):
        if self._kite is not None:
            return self._kite
        from kiteconnect import KiteConnect
        from broker_auth import TokenManager
        import credentials as cr

        api_key = getattr(cr, "ZERODHA_API_KEY", "")
        if not api_key:
            raise ValueError("ZERODHA_API_KEY not set in credentials.py")

        kite = KiteConnect(api_key=api_key)
        tm = TokenManager()
        token = tm.get("zerodha")
        if not token:
            raise RuntimeError(
                "Zerodha access token expired or missing.\n"
                "Run: python3 broker.py login zerodha"
            )
        kite.set_access_token(token)
        self._kite = kite
        return kite

    @property
    def mode(self) -> str:
        return "zerodha"

    @classmethod
    def login(cls, request_token: str = None) -> str:
        """
        Generate access token from request_token (or auto via TOTP).
        Returns the new access_token.
        """
        from kiteconnect import KiteConnect
        from broker_auth import TokenManager
        import credentials as cr
        import pyotp

        api_key    = getattr(cr, "ZERODHA_API_KEY", "")
        api_secret = getattr(cr, "ZERODHA_API_SECRET", "")
        totp_key   = getattr(cr, "ZERODHA_TOTP_KEY", "")

        if not api_key or not api_secret:
            raise ValueError("ZERODHA_API_KEY and ZERODHA_API_SECRET must be set in credentials.py")

        kite = KiteConnect(api_key=api_key)

        if not request_token and totp_key:
            # Auto-login via TOTP + selenium (or show the URL to open manually)
            print(f"Open this URL in browser to get request_token:")
            print(f"  https://kite.trade/connect/login?api_key={api_key}&v=3")
            print("Then run: python3 broker.py login zerodha <request_token>")
            return ""

        if not request_token:
            raise ValueError("Provide request_token or set ZERODHA_TOTP_KEY for auto-login")

        session = kite.generate_session(request_token, api_secret=api_secret)
        access_token = session["access_token"]
        TokenManager().save("zerodha", access_token=access_token)
        print(f"Zerodha token saved. Valid until tomorrow 6 AM.")
        return access_token

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        from kiteconnect import KiteConnect
        kite = self._get_kite()
        try:
            order_id = kite.place_order(
                tradingsymbol=req.symbol,
                exchange=kite.EXCHANGE_NSE,
                transaction_type=kite.TRANSACTION_TYPE_BUY,
                quantity=req.shares,
                product=kite.PRODUCT_CNC,        # CNC = delivery
                order_type=kite.ORDER_TYPE_LIMIT,
                price=round(req.entry_price, 2),
                validity=kite.VALIDITY_DAY,
                tag=f"swing_{req.strategy_version}",
                variety=kite.VARIETY_REGULAR,
            )
            return OrderResult(
                success=True, order_id=order_id,
                symbol=req.symbol, action="BUY",
                filled_price=req.entry_price, filled_shares=req.shares,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Zerodha order placed: {order_id}",
            )
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Zerodha BUY failed: {e}",
            )

    def submit_sell(self, position_id, price, shares, reason,
                    market_regime=None, partial=False, new_stop=None) -> OrderResult:
        kite = self._get_kite()
        # position_id here is the symbol (Zerodha doesn't use numeric position IDs)
        symbol = str(position_id)
        try:
            order_id = kite.place_order(
                tradingsymbol=symbol,
                exchange=kite.EXCHANGE_NSE,
                transaction_type=kite.TRANSACTION_TYPE_SELL,
                quantity=shares,
                product=kite.PRODUCT_CNC,
                order_type=kite.ORDER_TYPE_LIMIT,
                price=round(price, 2),
                validity=kite.VALIDITY_DAY,
                variety=kite.VARIETY_REGULAR,
            )
            return OrderResult(
                success=True, order_id=order_id,
                symbol=symbol, action="SELL",
                filled_price=price, filled_shares=shares,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Zerodha SELL order: {order_id}",
            )
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=symbol, action="SELL",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Zerodha SELL failed: {e}",
            )

    def get_positions(self) -> List[Dict]:
        kite = self._get_kite()
        raw = kite.positions()
        positions = []
        for p in raw.get("net", []):
            if p.get("quantity", 0) != 0:
                positions.append({
                    "symbol":        p["tradingsymbol"],
                    "shares_open":   abs(p["quantity"]),
                    "entry_price":   p.get("average_price", 0),
                    "last_price":    p.get("last_price", 0),
                    "unrealised_pnl": p.get("unrealised", 0),
                    "product":       p.get("product", "CNC"),
                })
        return positions

    def get_portfolio(self) -> Dict:
        kite = self._get_kite()
        margins = kite.margins(segment=kite.MARGIN_EQUITY)
        return {
            "cash":         margins.get("available", {}).get("cash", 0),
            "equity_value": margins.get("utilised", {}).get("equity", 0),
            "total_value":  margins.get("net", 0),
            "total_pnl":    0,
        }

    def get_live_price(self, symbol: str) -> Optional[float]:
        kite = self._get_kite()
        try:
            data = kite.ltp([f"NSE:{symbol}"])
            return data[f"NSE:{symbol}"]["last_price"]
        except Exception:
            return None


# ── Fyers Broker ───────────────────────────────────────────────────────────────

class FyersBroker(BaseBroker):
    """
    Fyers API v3 broker.

    Setup:
      1. Create app at https://myapi.fyers.in/
      2. Set FYERS_CLIENT_ID, FYERS_SECRET_KEY, FYERS_TOTP_KEY in credentials.py
      3. Run: python3 broker.py login fyers
      4. Tokens auto-renew daily via TOTP.
    """

    def __init__(self):
        self._fyers = None

    def _get_fyers(self):
        if self._fyers is not None:
            return self._fyers
        from fyers_apiv3 import fyersModel
        from broker_auth import TokenManager
        import credentials as cr

        client_id = getattr(cr, "FYERS_CLIENT_ID", "")
        if not client_id:
            raise ValueError("FYERS_CLIENT_ID not set in credentials.py")

        tm = TokenManager()
        token = tm.get("fyers")
        if not token:
            raise RuntimeError(
                "Fyers access token expired or missing.\n"
                "Run: python3 broker.py login fyers"
            )
        fyers = fyersModel.FyersModel(
            client_id=client_id,
            is_async=False,
            token=token,
            log_path="",
        )
        self._fyers = fyers
        return fyers

    @property
    def mode(self) -> str:
        return "fyers"

    @classmethod
    def login(cls, auth_code: str = None) -> str:
        """Generate Fyers access token. Prints login URL if auth_code not provided."""
        from fyers_apiv3 import fyersModel
        from broker_auth import TokenManager
        import credentials as cr

        client_id   = getattr(cr, "FYERS_CLIENT_ID", "")
        secret_key  = getattr(cr, "FYERS_SECRET_KEY", "")
        redirect_uri = getattr(cr, "FYERS_REDIRECT_URI", "https://127.0.0.1")

        if not client_id or not secret_key:
            raise ValueError("FYERS_CLIENT_ID and FYERS_SECRET_KEY must be set in credentials.py")

        session = fyersModel.SessionModel(
            client_id=client_id,
            secret_key=secret_key,
            redirect_uri=redirect_uri,
            response_type="code",
            grant_type="authorization_code",
        )

        if not auth_code:
            url = session.generate_authcode()
            print(f"Open this URL in browser to get auth_code:")
            print(f"  {url}")
            print("Then run: python3 broker.py login fyers <auth_code>")
            return ""

        session.set_token(auth_code)
        resp = session.generate_token()
        access_token = resp.get("access_token", "")
        if access_token:
            TokenManager().save("fyers", access_token=f"{client_id}:{access_token}")
            print("Fyers token saved.")
        return access_token

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        fyers = self._get_fyers()
        data = {
            "symbol":        f"NSE:{req.symbol}-EQ",
            "qty":           req.shares,
            "type":          1,          # Limit order
            "side":          1,          # Buy
            "productType":   "CNC",      # Delivery
            "limitPrice":    round(req.entry_price, 2),
            "stopPrice":     0,
            "validity":      "DAY",
            "disclosedQty":  0,
            "offlineOrder":  False,
        }
        try:
            resp = fyers.place_order(data=data)
            if resp.get("s") == "ok":
                return OrderResult(
                    success=True, order_id=resp.get("id"),
                    symbol=req.symbol, action="BUY",
                    filled_price=req.entry_price, filled_shares=req.shares,
                    position_id=None,
                    timestamp=datetime.now().isoformat(),
                    message=f"Fyers order: {resp.get('id')}",
                )
            raise ValueError(resp.get("message", str(resp)))
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Fyers BUY failed: {e}",
            )

    def submit_sell(self, position_id, price, shares, reason,
                    market_regime=None, partial=False, new_stop=None) -> OrderResult:
        fyers = self._get_fyers()
        symbol = str(position_id)
        data = {
            "symbol":       f"NSE:{symbol}-EQ",
            "qty":          shares,
            "type":         1,
            "side":         -1,         # Sell
            "productType":  "CNC",
            "limitPrice":   round(price, 2),
            "stopPrice":    0,
            "validity":     "DAY",
            "disclosedQty": 0,
            "offlineOrder": False,
        }
        try:
            resp = fyers.place_order(data=data)
            if resp.get("s") == "ok":
                return OrderResult(
                    success=True, order_id=resp.get("id"),
                    symbol=symbol, action="SELL",
                    filled_price=price, filled_shares=shares,
                    position_id=None,
                    timestamp=datetime.now().isoformat(),
                    message=f"Fyers SELL: {resp.get('id')}",
                )
            raise ValueError(resp.get("message", str(resp)))
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=symbol, action="SELL",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Fyers SELL failed: {e}",
            )

    def get_positions(self) -> List[Dict]:
        fyers = self._get_fyers()
        resp = fyers.positions()
        positions = []
        for p in (resp.get("netPositions") or []):
            if p.get("netQty", 0) != 0:
                positions.append({
                    "symbol":        p["symbol"].replace("NSE:", "").replace("-EQ", ""),
                    "shares_open":   abs(p["netQty"]),
                    "entry_price":   p.get("netAvg", 0),
                    "last_price":    p.get("ltp", 0),
                    "unrealised_pnl": p.get("unrealizedProfit", 0),
                })
        return positions

    def get_portfolio(self) -> Dict:
        fyers = self._get_fyers()
        resp = fyers.funds()
        funds = {f["title"]: f["equityAmount"] for f in (resp.get("fund_limit") or [])}
        cash = funds.get("Available Balance", funds.get("Total Balance", 0))
        return {
            "cash":        cash,
            "equity_value": funds.get("Used Margin", 0),
            "total_value": funds.get("Total Balance", cash),
            "total_pnl":   0,
        }

    def get_live_price(self, symbol: str) -> Optional[float]:
        fyers = self._get_fyers()
        try:
            resp = fyers.quotes({"symbols": f"NSE:{symbol}-EQ"})
            return resp["d"][0]["v"]["lp"]
        except Exception:
            return None


# ── Angel One SmartAPI Broker ──────────────────────────────────────────────────

class AngelBroker(BaseBroker):
    """
    Angel One SmartAPI broker.

    Setup:
      1. Register at https://smartapi.angelbroking.com/
      2. Set ANGEL_API_KEY, ANGEL_CLIENT_ID, ANGEL_PASSWORD, ANGEL_TOTP_KEY
      3. Angel supports auto-login — no browser redirect needed.
      4. Run: python3 broker.py login angel  (auto-renews via TOTP)
    """

    def __init__(self):
        self._smart = None
        self._jwt   = None

    def _get_smart(self):
        if self._smart is not None:
            return self._smart, self._jwt
        from SmartApi import SmartConnect
        from broker_auth import TokenManager
        import credentials as cr
        import pyotp

        api_key    = getattr(cr, "ANGEL_API_KEY", "")
        client_id  = getattr(cr, "ANGEL_CLIENT_ID", "")
        password   = getattr(cr, "ANGEL_PASSWORD", "")
        totp_key   = getattr(cr, "ANGEL_TOTP_KEY", "")

        if not all([api_key, client_id, password]):
            raise ValueError("ANGEL_API_KEY, ANGEL_CLIENT_ID, ANGEL_PASSWORD must be set in credentials.py")

        tm = TokenManager()
        jwt = tm.get("angel")
        if jwt:
            smart = SmartConnect(api_key=api_key)
            smart.setAccessToken(jwt.replace("Bearer ", "").strip())
            self._smart = smart
            self._jwt   = jwt
            return smart, jwt

        # Auto-login
        totp = pyotp.TOTP(totp_key).now() if totp_key else ""
        smart = SmartConnect(api_key=api_key)
        session = smart.generateSession(client_id, password, totp)
        if session.get("status") and session.get("data"):
            jwt = session["data"]["jwtToken"]
            tm.save("angel", access_token=jwt,
                    refresh_token=session["data"].get("refreshToken", ""))
            self._smart = smart
            self._jwt   = jwt
            return smart, jwt
        raise RuntimeError(f"Angel One login failed: {session.get('message', 'Unknown error')}")

    @classmethod
    def login(cls) -> str:
        """Auto-login using credentials + TOTP."""
        broker = cls()
        smart, jwt = broker._get_smart()
        print(f"Angel One login successful.")
        return jwt

    @property
    def mode(self) -> str:
        return "angel"

    def _get_token_for_symbol(self, symbol: str) -> str:
        """Get Angel One instrument token for NSE symbol."""
        smart, _ = self._get_smart()
        try:
            data = smart.searchScrip(exchange="NSE", searchscrip=symbol)
            for item in (data.get("data") or []):
                if item.get("tradingsymbol") == symbol and item.get("exch_seg") == "NSE":
                    return item["symboltoken"]
        except Exception:
            pass
        return ""

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        smart, _ = self._get_smart()
        token = self._get_token_for_symbol(req.symbol)
        params = {
            "variety":       "NORMAL",
            "tradingsymbol": req.symbol,
            "symboltoken":   token,
            "transactiontype": "BUY",
            "exchange":      "NSE",
            "ordertype":     "LIMIT",
            "producttype":   "DELIVERY",
            "duration":      "DAY",
            "price":         str(round(req.entry_price, 2)),
            "squareoff":     "0",
            "stoploss":      "0",
            "quantity":      str(req.shares),
        }
        try:
            resp = smart.placeOrder(params)
            if resp.get("status"):
                return OrderResult(
                    success=True, order_id=resp.get("data", {}).get("orderid"),
                    symbol=req.symbol, action="BUY",
                    filled_price=req.entry_price, filled_shares=req.shares,
                    position_id=None,
                    timestamp=datetime.now().isoformat(),
                    message=f"Angel order: {resp.get('data', {}).get('orderid')}",
                )
            raise ValueError(resp.get("message", str(resp)))
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Angel BUY failed: {e}",
            )

    def submit_sell(self, position_id, price, shares, reason,
                    market_regime=None, partial=False, new_stop=None) -> OrderResult:
        smart, _ = self._get_smart()
        symbol = str(position_id)
        token  = self._get_token_for_symbol(symbol)
        params = {
            "variety":       "NORMAL",
            "tradingsymbol": symbol,
            "symboltoken":   token,
            "transactiontype": "SELL",
            "exchange":      "NSE",
            "ordertype":     "LIMIT",
            "producttype":   "DELIVERY",
            "duration":      "DAY",
            "price":         str(round(price, 2)),
            "squareoff":     "0",
            "stoploss":      "0",
            "quantity":      str(shares),
        }
        try:
            resp = smart.placeOrder(params)
            if resp.get("status"):
                return OrderResult(
                    success=True, order_id=resp.get("data", {}).get("orderid"),
                    symbol=symbol, action="SELL",
                    filled_price=price, filled_shares=shares,
                    position_id=None,
                    timestamp=datetime.now().isoformat(),
                    message=f"Angel SELL: {resp.get('data', {}).get('orderid')}",
                )
            raise ValueError(resp.get("message", str(resp)))
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=symbol, action="SELL",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Angel SELL failed: {e}",
            )

    def get_positions(self) -> List[Dict]:
        smart, _ = self._get_smart()
        resp = smart.position()
        positions = []
        for p in (resp.get("data") or []):
            qty = int(p.get("netqty", 0))
            if qty != 0:
                positions.append({
                    "symbol":        p["tradingsymbol"],
                    "shares_open":   abs(qty),
                    "entry_price":   float(p.get("netavgprice", 0)),
                    "last_price":    float(p.get("ltp", 0)),
                    "unrealised_pnl": float(p.get("unrealised", 0)),
                })
        return positions

    def get_portfolio(self) -> Dict:
        smart, _ = self._get_smart()
        resp = smart.rmsLimit()
        data = resp.get("data", {})
        return {
            "cash":         float(data.get("availablecash", 0)),
            "equity_value": float(data.get("utiliseddpmargin", 0)),
            "total_value":  float(data.get("net", 0)),
            "total_pnl":    0,
        }

    def get_live_price(self, symbol: str) -> Optional[float]:
        smart, _ = self._get_smart()
        try:
            token = self._get_token_for_symbol(symbol)
            resp  = smart.ltpData("NSE", symbol, token)
            return float(resp["data"]["ltp"])
        except Exception:
            return None


# ── Upstox Broker ──────────────────────────────────────────────────────────────

class UpstoxBroker(BaseBroker):
    """
    Upstox API v3 broker.

    Setup:
      1. Create app at https://developer.upstox.com/
      2. Set UPSTOX_API_KEY, UPSTOX_API_SECRET, UPSTOX_TOTP_KEY in credentials.py
      3. Run: python3 broker.py login upstox  (opens login URL)
      4. After auth, paste the code parameter from the redirect URL.
    """

    def __init__(self):
        self._config = None

    def _get_config(self):
        if self._config is not None:
            return self._config
        import upstox_client
        from broker_auth import TokenManager
        import credentials as cr

        api_key = getattr(cr, "UPSTOX_API_KEY", "")
        if not api_key:
            raise ValueError("UPSTOX_API_KEY not set in credentials.py")

        tm = TokenManager()
        token = tm.get("upstox")
        if not token:
            raise RuntimeError(
                "Upstox access token expired or missing.\n"
                "Run: python3 broker.py login upstox"
            )
        config = upstox_client.Configuration()
        config.access_token = token
        self._config = config
        return config

    @classmethod
    def login(cls, code: str = None) -> str:
        """Get Upstox access token from auth code, or print login URL."""
        import upstox_client
        from broker_auth import TokenManager
        import credentials as cr
        import urllib.parse, urllib.request, json

        api_key     = getattr(cr, "UPSTOX_API_KEY", "")
        api_secret  = getattr(cr, "UPSTOX_API_SECRET", "")
        redirect    = getattr(cr, "UPSTOX_REDIRECT_URI", "https://127.0.0.1/")

        if not api_key or not api_secret:
            raise ValueError("UPSTOX_API_KEY and UPSTOX_API_SECRET must be set in credentials.py")

        if not code:
            login_url = (
                f"https://api.upstox.com/v2/login/authorization/dialog"
                f"?response_type=code&client_id={api_key}&redirect_uri={urllib.parse.quote(redirect)}"
            )
            print("Open in browser to get auth code:")
            print(f"  {login_url}")
            print("Then run: python3 broker.py login upstox <code>")
            return ""

        # Exchange code for access_token
        payload = urllib.parse.urlencode({
            "code":          code,
            "client_id":     api_key,
            "client_secret": api_secret,
            "redirect_uri":  redirect,
            "grant_type":    "authorization_code",
        }).encode()
        req = urllib.request.Request(
            "https://api.upstox.com/v2/login/authorization/token",
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        access_token = data.get("access_token", "")
        if access_token:
            TokenManager().save("upstox", access_token=access_token)
            print("Upstox token saved.")
        return access_token

    @property
    def mode(self) -> str:
        return "upstox"

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        import upstox_client
        config = self._get_config()
        api = upstox_client.OrderApi(upstox_client.ApiClient(config))
        body = upstox_client.PlaceOrderRequest(
            quantity=req.shares,
            product="D",            # D = Delivery
            validity="DAY",
            price=round(req.entry_price, 2),
            tag=f"swing_{req.strategy_version}",
            instrument_token=f"NSE_EQ|{req.symbol}",
            order_type="LIMIT",
            transaction_type="BUY",
            disclosed_quantity=0,
            trigger_price=0,
            is_amo=False,
        )
        try:
            resp = api.place_order(body, api_version="v3")
            return OrderResult(
                success=True, order_id=resp.data.order_id,
                symbol=req.symbol, action="BUY",
                filled_price=req.entry_price, filled_shares=req.shares,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Upstox order: {resp.data.order_id}",
            )
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Upstox BUY failed: {e}",
            )

    def submit_sell(self, position_id, price, shares, reason,
                    market_regime=None, partial=False, new_stop=None) -> OrderResult:
        import upstox_client
        config = self._get_config()
        api = upstox_client.OrderApi(upstox_client.ApiClient(config))
        symbol = str(position_id)
        body = upstox_client.PlaceOrderRequest(
            quantity=shares,
            product="D",
            validity="DAY",
            price=round(price, 2),
            instrument_token=f"NSE_EQ|{symbol}",
            order_type="LIMIT",
            transaction_type="SELL",
            disclosed_quantity=0,
            trigger_price=0,
            is_amo=False,
        )
        try:
            resp = api.place_order(body, api_version="v3")
            return OrderResult(
                success=True, order_id=resp.data.order_id,
                symbol=symbol, action="SELL",
                filled_price=price, filled_shares=shares,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Upstox SELL: {resp.data.order_id}",
            )
        except Exception as e:
            return OrderResult(
                success=False, order_id=None,
                symbol=symbol, action="SELL",
                filled_price=0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Upstox SELL failed: {e}",
            )

    def get_positions(self) -> List[Dict]:
        import upstox_client
        config = self._get_config()
        api = upstox_client.PortfolioApi(upstox_client.ApiClient(config))
        try:
            resp = api.get_positions(api_version="v3")
            positions = []
            for p in (resp.data or []):
                if p.quantity != 0:
                    positions.append({
                        "symbol":        p.trading_symbol,
                        "shares_open":   abs(p.quantity),
                        "entry_price":   p.average_price or 0,
                        "last_price":    p.last_price or 0,
                        "unrealised_pnl": p.pnl or 0,
                    })
            return positions
        except Exception:
            return []

    def get_portfolio(self) -> Dict:
        import upstox_client
        config = self._get_config()
        api = upstox_client.UserApi(upstox_client.ApiClient(config))
        try:
            resp = api.get_fund_and_margin(api_version="v3", segment="SEC")
            d = resp.data.equity if resp.data else None
            if d:
                return {
                    "cash":        d.available_margin or 0,
                    "equity_value": d.used_margin or 0,
                    "total_value": (d.available_margin or 0) + (d.used_margin or 0),
                    "total_pnl":   0,
                }
        except Exception:
            pass
        return {"cash": 0, "equity_value": 0, "total_value": 0, "total_pnl": 0}

    def get_live_price(self, symbol: str) -> Optional[float]:
        import upstox_client
        config = self._get_config()
        api = upstox_client.MarketQuoteApi(upstox_client.ApiClient(config))
        try:
            resp = api.get_ltp(f"NSE_EQ|{symbol}", api_version="v3")
            return list(resp.data.values())[0].last_price
        except Exception:
            return None


# ── SEMI_AUTO Broker ──────────────────────────────────────────────────────────

class SemiAutoBroker(BaseBroker):
    """
    SEMI_AUTO mode — BUY orders are queued for manual dashboard approval.

    Workflow:
      1. Signal engine generates OrderRequest
      2. SemiAutoBroker.submit_buy() saves it to pending_approvals DB table
      3. Dashboard shows the queue: "3 orders awaiting approval"
      4. Trader clicks Approve → execute_approval() sends to underlying broker
      5. Trader clicks Reject  → mark as REJECTED, skip

    The underlying broker determines where approved orders go:
      - 'paper'   → virtual execution (development / testing)
      - 'zerodha' → live NSE order (production)
      - etc.

    Usage:
        broker = SemiAutoBroker(underlying=PaperBroker())
        # or via env:
        EXECUTION_MODE=semi_auto  →  SemiAutoBroker(PaperBroker())
    """

    def __init__(self, underlying: BaseBroker = None):
        self._underlying = underlying or PaperBroker()

    @property
    def mode(self) -> str:
        return "semi_auto"

    def submit_buy(self, req: OrderRequest) -> OrderResult:
        """Queue order for manual approval — does NOT execute immediately."""
        from paper_engine import add_pending_approval
        from broker_safety import BrokerSafetyLayer
        from paper_engine import get_portfolio_state

        # Run safety checks first — don't even queue unsafe orders
        state = get_portfolio_state()
        passed, failures = BrokerSafetyLayer.validate_order(
            req, state, broker_mode="semi_auto", skip_market_hours=True
        )
        if not passed:
            msg = " | ".join(failures[:2])
            return OrderResult(
                success=False, order_id=None,
                symbol=req.symbol, action="BUY",
                filled_price=0.0, filled_shares=0,
                position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"BLOCKED (pre-queue) — {msg}",
            )

        approval_id = add_pending_approval(req)
        return OrderResult(
            success=True,
            order_id=approval_id,
            symbol=req.symbol,
            action="BUY_PENDING",
            filled_price=req.entry_price,
            filled_shares=req.shares,
            position_id=None,
            timestamp=datetime.now().isoformat(),
            message=(
                f"⏳ Queued #{approval_id} — {req.shares} {req.symbol} @ ₹{req.entry_price:.2f}"
                f" | Score {req.score} Conf {req.confidence}%"
            ),
        )

    def execute_approval(self, approval_id: int) -> OrderResult:
        """
        Called from dashboard when trader clicks 'Approve'.
        Reconstructs OrderRequest from stored JSON and sends to underlying broker.
        """
        import json as _json
        from paper_engine import get_pending_approval, update_approval_status

        rec = get_pending_approval(approval_id)
        if not rec:
            return OrderResult(
                success=False, order_id=None, symbol="?", action="BUY",
                filled_price=0, filled_shares=0, position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Approval #{approval_id} not found",
            )
        if rec["status"] != "PENDING":
            return OrderResult(
                success=False, order_id=None, symbol=rec["symbol"], action="BUY",
                filled_price=0, filled_shares=0, position_id=None,
                timestamp=datetime.now().isoformat(),
                message=f"Approval #{approval_id} is already {rec['status']}",
            )

        # Reconstruct OrderRequest from stored data
        try:
            extra = _json.loads(rec.get("signal_data") or "{}")
        except Exception:
            extra = {}

        req = OrderRequest(
            symbol=rec["symbol"],
            action="BUY",
            shares=rec["shares"],
            entry_price=rec["entry_price"],
            stop_loss=rec["stop_loss"],
            target_1=rec["target_1"],
            target_2=rec["target_2"],
            target_3=extra.get("target_3"),
            sector=rec.get("sector"),
            score=rec.get("score"),
            confidence=rec.get("confidence"),
            atr=extra.get("atr"),
            market_regime=rec.get("market_regime"),
            setup_type=rec.get("setup_type"),
            entry_reason=rec.get("entry_reason"),
            strategy_version=extra.get("strategy_version", STRATEGY_VERSION),
            score_components=extra.get("score_components"),
            patterns=extra.get("patterns"),
            candlestick_pats=extra.get("candlestick_pats"),
        )

        result = self._underlying.submit_buy(req)
        new_status = "APPROVED" if result.success else "FAILED"
        update_approval_status(approval_id, new_status)
        return result

    def reject_approval(self, approval_id: int) -> None:
        """Mark an approval as REJECTED (no order placed)."""
        from paper_engine import update_approval_status
        update_approval_status(approval_id, "REJECTED")

    def submit_sell(self, position_id, price, shares, reason,
                    market_regime=None, partial=False, new_stop=None):
        """Sell delegates directly to underlying — no approval gate on exits."""
        return self._underlying.submit_sell(
            position_id, price, shares, reason, market_regime, partial, new_stop
        )

    def get_positions(self):
        return self._underlying.get_positions()

    def get_portfolio(self):
        return self._underlying.get_portfolio()

    def get_live_price(self, symbol):
        return self._underlying.get_live_price(symbol)


# ── Factory ────────────────────────────────────────────────────────────────────

class BrokerFactory:
    """
    Creates the appropriate broker for the current execution mode.

    Mode resolved from (in priority order):
      1. EXECUTION_MODE environment variable
      2. credentials.py EXECUTION_MODE attribute
      3. Default: 'paper'

    Usage:
        broker = BrokerFactory.create()            # auto-resolves mode
        broker = BrokerFactory.create('paper')     # force paper
        broker = BrokerFactory.create('semi_auto') # approval queue
        broker = BrokerFactory.create('zerodha')   # Zerodha live
        broker = BrokerFactory.create('fyers')     # Fyers live
        broker = BrokerFactory.create('angel')     # Angel One live
        broker = BrokerFactory.create('upstox')    # Upstox live
    """

    _live_registry: Dict[str, type] = {
        "zerodha": ZerodhaBroker,
        "fyers":   FyersBroker,
        "angel":   AngelBroker,
        "upstox":  UpstoxBroker,
    }

    @classmethod
    def create(cls, mode: str = None) -> BaseBroker:
        from broker_safety import get_execution_mode
        if mode is None:
            mode = get_execution_mode()
        mode = mode.lower().strip()

        if mode == "paper":
            return PaperBroker()

        if mode == "semi_auto":
            # SEMI_AUTO wraps PaperBroker by default;
            # set SEMI_AUTO_UNDERLYING=zerodha in credentials.py for live approval queue
            try:
                import credentials as cr
                underlying_mode = getattr(cr, "SEMI_AUTO_UNDERLYING", "paper").lower()
            except ImportError:
                underlying_mode = "paper"
            if underlying_mode == "paper":
                underlying = PaperBroker()
            else:
                broker_cls = cls._live_registry.get(underlying_mode)
                underlying = broker_cls() if broker_cls else PaperBroker()
            return SemiAutoBroker(underlying=underlying)

        broker_cls = cls._live_registry.get(mode)
        if not broker_cls:
            raise ValueError(
                f"Unknown execution mode: '{mode}'. "
                f"Valid modes: paper, semi_auto, {', '.join(cls._live_registry)}"
            )
        return broker_cls()

    @classmethod
    def register(cls, mode: str, broker_cls: type) -> None:
        """Register a custom broker implementation."""
        cls._live_registry[mode] = broker_cls


# ── CLI login helper ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    args = sys.argv[1:]

    if len(args) < 2 or args[0] != "login":
        print("Usage: python3 broker.py login <zerodha|fyers|angel|upstox> [token/code]")
        print()
        print("Token status:")
        from broker_auth import TokenManager
        for broker, status in TokenManager().status().items():
            print(f"  {broker:<10} {status}")
        sys.exit(0)

    broker_name = args[1].lower()
    token_arg   = args[2] if len(args) > 2 else None

    if broker_name == "zerodha":
        ZerodhaBroker.login(request_token=token_arg)
    elif broker_name == "fyers":
        FyersBroker.login(auth_code=token_arg)
    elif broker_name == "angel":
        AngelBroker.login()
    elif broker_name == "upstox":
        UpstoxBroker.login(code=token_arg)
    else:
        print(f"Unknown broker: {broker_name}")
