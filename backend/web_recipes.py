"""Compat alias: moved to backend.recipes.infrastructure.web_recipes. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.infrastructure import web_recipes as _m
sys.modules[__name__] = _m
