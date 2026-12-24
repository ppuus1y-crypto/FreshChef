"""Compat alias: moved to backend.household.schemas. Same module object."""
import sys
from .household import schemas as _m
sys.modules[__name__] = _m
