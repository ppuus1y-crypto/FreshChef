"""Compat alias: moved to backend.food_knowledge.domain.reference_lists. Same module object, so monkeypatch targets keep working."""
import sys
from .food_knowledge.domain import reference_lists as _m
sys.modules[__name__] = _m
