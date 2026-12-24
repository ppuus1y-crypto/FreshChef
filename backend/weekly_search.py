"""Compat alias: moved to backend.meal_planning.application.search. Same module object, so monkeypatch targets keep working."""
import sys
from .meal_planning.application import search as _m
sys.modules[__name__] = _m
