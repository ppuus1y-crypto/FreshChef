"""Compat alias: moved to backend.pricing.interface.router. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.interface import router as _m
sys.modules[__name__] = _m
