"""Compat alias: moved to backend.recipes.interface.schemas. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.interface import schemas as _m
sys.modules[__name__] = _m
