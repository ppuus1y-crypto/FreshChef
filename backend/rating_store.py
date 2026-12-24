"""Compat alias: moved to backend.recipes.infrastructure.rating_store. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.infrastructure import rating_store as _m
sys.modules[__name__] = _m
