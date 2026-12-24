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


def test_kernel_depends_on_nothing_outside_kernel():
    """kernel is the bottom layer: no feature module, no ORM models, no parent-package imports."""
    kernel = BACKEND / "kernel"
    local = {f.stem for f in kernel.glob("*.py")}
    for file in kernel.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.level == 1, f"kernel/{file.name} imports from outside kernel: {'.' * node.level}{node.module}"
                assert (node.module or "").split(".")[0] in local | {""}, f"kernel/{file.name} imports {node.module}"


def test_compat_aliases_contain_no_logic():
    """Old module paths that only forward to kernel must stay three-line aliases."""
    for name in ("clock", "errors", "cloud", "http_safety", "observability", "db"):
        text = (BACKEND / f"{name}.py").read_text(encoding="utf-8")
        assert "sys.modules[__name__] = _m" in text and len(text.splitlines()) <= 8, name


def test_integrations_depend_only_on_kernel_and_themselves():
    """integrations are adapters for contexts to call; they must never import a business context."""
    root = BACKEND / "integrations"
    for file in root.rglob("*.py"):
        package_depth = len(file.relative_to(BACKEND).parts) - 1  # folders between backend/ and the file
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level > package_depth:
                top = (node.module or "").split(".")[0]
                assert node.level == package_depth + 1 and top in {"kernel", "integrations"}, (
                    f"{file.relative_to(BACKEND).as_posix()} imports {'.' * node.level}{node.module}")


FORBIDDEN_IN_DOMAIN = {"fastapi", "sqlalchemy", "pydantic", "starlette", "httpx", "psycopg"}


def test_domain_layers_are_pure():
    """A context's domain/ may use the standard library, kernel and its own domain only."""
    for file in BACKEND.glob("*/domain/*.py"):
        context = file.relative_to(BACKEND).parts[0]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [(node.module or "").split(".")[0]]
            elif isinstance(node, ast.ImportFrom):
                # level 1 = this domain package; level 3 = backend; anything else crosses a layer
                top = (node.module or "").split(".")[0]
                assert node.level == 1 or (node.level == 3 and top == "kernel"), (
                    f"{context}/domain/{file.name} imports {'.' * node.level}{node.module}")
                continue
            else:
                continue
            assert not FORBIDDEN_IN_DOMAIN & set(names), f"{context}/domain/{file.name} imports {names}"


NOT_CONTEXTS = {"kernel", "integrations", "api", "core", "m2", "data", "__pycache__"}


def contexts():
    return {d.name for d in BACKEND.iterdir() if d.is_dir() and (d / "__init__.py").exists() and d.name not in NOT_CONTEXTS}


def cross_context_imports():
    """(file, line, target) for every import of another context that does not go through its api module."""
    known = contexts()
    found = []
    for file in sorted(BACKEND.rglob("*.py")):
        parts = file.relative_to(BACKEND).parts
        if parts[0] not in known:
            continue
        own = parts[0]
        package = list(parts[:-1])
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ImportFrom) and node.level):
                continue
            base = package[: len(package) - (node.level - 1)]
            target = base + (node.module.split(".") if node.module else [])
            if not target or target[0] not in known or target[0] == own:
                continue
            if len(target) == 1:                       # "from ..other import api"
                imported = {a.name for a in node.names}
                ok = imported == {"api"}
            else:
                ok = target[1] == "api" and len(target) == 2
            if not ok:
                found.append(f"{file.relative_to(BACKEND).as_posix()}:{node.lineno} -> {'.'.join(target)}")
    return found


def test_contexts_talk_only_through_api_modules():
    """Another context's domain, infrastructure, models or router are private to that context."""
    assert cross_context_imports() == []


def test_the_cross_context_rule_catches_violations():
    bad = BACKEND / "identity" / "_probe_violation.py"
    bad.write_text("from ..household.models import FamilySettings" + chr(10), encoding="utf-8")
    try:
        assert any("_probe_violation" in line for line in cross_context_imports())
    finally:
        bad.unlink()
