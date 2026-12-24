"""Compat alias: moved to backend.recipes.application.preferences. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.application import preferences as _m
sys.modules[__name__] = _m
