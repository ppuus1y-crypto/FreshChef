"""Compat alias: moved to backend.identity.schemas. Same module object, so monkeypatch targets keep working."""
import sys
from .identity import schemas as _m
sys.modules[__name__] = _m
