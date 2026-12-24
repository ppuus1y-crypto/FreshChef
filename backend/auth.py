"""Compat alias: moved to backend.identity.router. Same module object, so monkeypatch targets keep working."""
import sys
from .identity import router as _m
sys.modules[__name__] = _m
