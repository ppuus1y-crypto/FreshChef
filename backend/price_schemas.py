"""Compat alias: moved to backend.pricing.interface.schemas. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.interface import schemas as _m
sys.modules[__name__] = _m
