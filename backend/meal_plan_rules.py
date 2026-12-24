"""Compat alias: moved to backend.meal_planning.application.planner. Same module object, so monkeypatch targets keep working."""
import sys
from .meal_planning.application import planner as _m
sys.modules[__name__] = _m
