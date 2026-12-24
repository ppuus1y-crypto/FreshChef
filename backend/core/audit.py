"""Compat alias: the audit helper now lives in backend.identity.service."""
import sys
from ..identity import service as _m
sys.modules[__name__] = _m
