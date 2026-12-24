"""Compat alias: moved to backend.shopping.actions. Same module object, so monkeypatch targets keep working."""
import sys
from .shopping import actions as _m
sys.modules[__name__] = _m
