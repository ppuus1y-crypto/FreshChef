"""Compat alias: moved to backend.kernel.envelope. Same module object, so monkeypatch targets and
string references (deploy/logging.json, tests) keep resolving. Remove when callers use the new path."""
import sys
from ..kernel import envelope as _m
sys.modules[__name__] = _m
