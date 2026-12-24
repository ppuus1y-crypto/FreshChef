"""Compat alias: moved to backend.recipes.application.translate. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.application import translate as _m
sys.modules[__name__] = _m
