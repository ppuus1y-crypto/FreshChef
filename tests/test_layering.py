"""Layering policy: shared HTTP helpers come from backend.api / backend.core, never from another router."""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
# Names that live in the shared layers; importing them from a router module re-creates router->router coupling.
SHARED = {
    "auth": {"ok", "message", "utc", "audit", "Limiter", "rate"},
    "ingredients": {"Member", "Ident", "QueryID", "days_value", "bool_query"},
    "masters": {"Member", "Admin", "Ident"},
}


def violations():
    found = []
    for file in sorted(BACKEND.rglob("*.py")):
        rel = file.relative_to(BACKEND)
        if rel.parts[0] == "m2":
            continue
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level and node.module in SHARED:
                bad = {a.name for a in node.names} & SHARED[node.module]
                if bad:
                    found.append(f"{rel.as_posix()}:{node.lineno} imports {sorted(bad)} from .{node.module}")
    return found


def test_shared_helpers_not_imported_from_routers():
    assert violations() == []


def test_shared_layers_do_not_import_routers():
    routers = {"auth", "ingredients", "masters", "recipes", "shopping", "weekly", "meal_plans", "prices"}
    for package in ("api", "core"):
        for file in (BACKEND / package).glob("*.py"):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.level:
                    assert (node.module or "").split(".")[0] not in routers, f"{package}/{file.name} imports router {node.module}"
