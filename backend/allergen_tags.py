"""Compat alias: moved to backend.food_knowledge.domain.allergens. Same module object, so monkeypatch targets keep working."""
import sys
from .food_knowledge.domain import allergens as _m
sys.modules[__name__] = _m
