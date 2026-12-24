"""Compat alias: moved to backend.intake.infrastructure.category_projection. Same module object, so monkeypatch targets keep working."""
import sys
from .intake.infrastructure import category_projection as _m
sys.modules[__name__] = _m
