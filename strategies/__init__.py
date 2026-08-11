"""strategies — two-strategy adapter layer for the NSE Swing Screener."""
from strategies.strategy_types import StrategySignal
from strategies.our_strategy import get_our_signal
from strategies.vivek_strategy import get_vivek_signal

__all__ = ["StrategySignal", "get_our_signal", "get_vivek_signal"]
