"""Ensure V1 project root is importable from backend modules."""
import os
import sys

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_V1_ROOT = os.path.dirname(_BACKEND_ROOT)

for _path in (_V1_ROOT, _BACKEND_ROOT):
    if _path not in sys.path:
        sys.path.insert(0, _path)
