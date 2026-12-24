"""Compat alias: moved to backend.identity.avatar. Same module object, so monkeypatch targets keep working."""
import sys
from .identity import avatar as _m
sys.modules[__name__] = _m
