"""Compat alias: moved to backend.integrations.llm.client. Same module object, so monkeypatch targets keep working."""
import sys
from .integrations.llm import client as _m
sys.modules[__name__] = _m
