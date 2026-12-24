"""Compat alias: moved to backend.food_knowledge.domain.food_names. Same module object, so monkeypatch targets keep working."""
import sys
from .food_knowledge.domain import food_names as _m
sys.modules[__name__] = _m
