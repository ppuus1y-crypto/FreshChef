"""Compat alias: moved to backend.intake.infrastructure.image_rules. Same module object, so monkeypatch targets keep working."""
import sys
from .intake.infrastructure import image_rules as _m
sys.modules[__name__] = _m
