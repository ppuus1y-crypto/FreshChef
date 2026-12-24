"""Compat alias: moved to backend.pricing.infrastructure.live_markets. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.infrastructure import live_markets as _m
sys.modules[__name__] = _m
