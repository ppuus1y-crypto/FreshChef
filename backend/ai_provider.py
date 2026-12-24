"""Compat alias: moved to backend.integrations.llm.openai_compat. Same module object, so monkeypatch targets keep working."""
import sys
from .integrations.llm import openai_compat as _m
sys.modules[__name__] = _m
