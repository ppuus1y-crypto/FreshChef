"""Compat alias: moved to backend.pricing.domain.verified_import. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.domain import verified_import as _m
sys.modules[__name__] = _m
