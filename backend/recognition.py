"""Compat alias: moved to backend.intake.interface.router. Same module object, so monkeypatch targets keep working."""
import sys
from .intake.interface import router as _m
sys.modules[__name__] = _m
