"""Compat alias: moved to backend.pricing.infrastructure.price_cache. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.infrastructure import price_cache as _m
sys.modules[__name__] = _m
