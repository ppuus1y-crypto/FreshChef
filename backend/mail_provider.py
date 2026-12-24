"""Compat alias: moved to backend.integrations.mail.smtp. Same module object, so monkeypatch targets keep working."""
import sys
from .integrations.mail import smtp as _m
sys.modules[__name__] = _m
