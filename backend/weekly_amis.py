"""Compat alias: moved to backend.pricing.infrastructure.amis. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.infrastructure import amis as _m
sys.modules[__name__] = _m
