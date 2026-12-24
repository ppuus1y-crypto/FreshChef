"""Compat alias: moved to backend.shopping.schemas. Same module object, so monkeypatch targets keep working."""
import sys
from .shopping import schemas as _m
sys.modules[__name__] = _m
