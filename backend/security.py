"""Compat shim (not an alias): the JWT primitives moved to backend.kernel.security and the
session-backed authorization to backend.identity.service. Both halves are re-exported here
so legacy imports of backend.security keep working."""
from .kernel.errors import APIError, fail  # noqa: F401
from .kernel.security import Claims, TTL, bearer, digest, invalid, key, now, require, unauthorized  # noqa: F401
from .identity.service import ROLES, authorized, issue  # noqa: F401
