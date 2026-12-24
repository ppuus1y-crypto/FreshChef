"""Compat alias: moved to backend.kernel.http_safety. Same module object, so monkeypatch targets and
string references (deploy/logging.json, tests) keep resolving. Remove when callers use the new path."""
import sys
from .kernel import http_safety as _m
sys.modules[__name__] = _m
