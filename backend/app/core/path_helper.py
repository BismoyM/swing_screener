"""Add parent swing_screener directory to sys.path so all existing modules are importable."""
import sys
import os

_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)
