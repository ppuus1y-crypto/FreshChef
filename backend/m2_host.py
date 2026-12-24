"""Compat alias: moved to backend.intake.infrastructure.m2_acl. Same module object, so monkeypatch targets keep working."""
import sys
from .intake.infrastructure import m2_acl as _m
sys.modules[__name__] = _m
