"""Compat alias: moved to backend.recipes.application.chat_settings. Same module object, so monkeypatch targets keep working."""
import sys
from .recipes.application import chat_settings as _m
sys.modules[__name__] = _m
