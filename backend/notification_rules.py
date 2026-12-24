"""Compat alias: moved to backend.notifications.rules. Same module object, so monkeypatch targets keep working."""
import sys
from .notifications import rules as _m
sys.modules[__name__] = _m
