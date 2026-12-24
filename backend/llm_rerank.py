"""Compat alias: moved to backend.recipes.application.rerank. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.application import rerank as _m
sys.modules[__name__] = _m
