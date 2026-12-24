"""Compat alias: moved to backend.food_knowledge.domain.synonyms. Same module object, so monkeypatch targets keep working."""
import sys
from .food_knowledge.domain import synonyms as _m
sys.modules[__name__] = _m
