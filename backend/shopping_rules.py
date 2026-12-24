"""Compat alias: moved to backend.shopping.rules. Same module object, so monkeypatch targets keep working."""
import sys
from .shopping import rules as _m
sys.modules[__name__] = _m
