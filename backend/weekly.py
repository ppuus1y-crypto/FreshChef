"""Compat alias: moved to backend.meal_planning.interface.draft_router. Same module object, so monkeypatch targets keep working."""
import sys
from .meal_planning.interface import draft_router as _m
sys.modules[__name__] = _m
