"""Compat alias: moved to backend.recipes.infrastructure.library. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.infrastructure import library as _m
sys.modules[__name__] = _m
