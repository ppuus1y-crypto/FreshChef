"""Compat alias: moved to backend.recipes.application.rules. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.application import rules as _m
sys.modules[__name__] = _m
