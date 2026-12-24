"""Compat alias: moved to backend.nutrition.rules. Same module object, so monkeypatch targets keep working."""
import sys
from .nutrition import rules as _m
sys.modules[__name__] = _m
