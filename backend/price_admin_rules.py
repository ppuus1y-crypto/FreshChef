"""Compat alias: moved to backend.pricing.domain.admin_rules. Same module object, so monkeypatch targets keep working."""
import sys
from .pricing.domain import admin_rules as _m
sys.modules[__name__] = _m
