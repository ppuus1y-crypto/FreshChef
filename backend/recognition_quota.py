"""Compat alias: moved to backend.intake.infrastructure.quota. Same module object, so monkeypatch targets keep working."""
import sys
from .intake.infrastructure import quota as _m
sys.modules[__name__] = _m
