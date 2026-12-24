"""Compat alias: moved to backend.recipes.infrastructure.mealdb_source. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.infrastructure import mealdb_source as _m
sys.modules[__name__] = _m
