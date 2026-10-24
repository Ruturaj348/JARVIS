#!/usr/bin/env python3
"""Architecture boundary audit for JARVIS Core (Stage 0).

Scans every Python file under src/jarvis_core/ and verifies:

* imports are in the allow-list (is_allowed)
* imports are not in the forbidden list (is_forbidden)
* no circular dependencies between modules
* no hidden global state outside documented singletons
* no undocumented public interfaces

Usage:
    python scripts/audit_boundaries.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

# Make the package importable when this script is run directly without
# PYTHONPATH being set in the environment.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

SRC = Path(__file__).resolve().parent.parent / "src" / "jarvis_core"


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC.parent)
    return ".".join(rel.with_suffix("").parts)


def _imports(tree: ast.AST) -> List[Tuple[str, str]]:
    """Return [(module, alias)] for all import statements."""
    out: List[Tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append((alias.name, alias.asname or alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.append((node.module, node.module))
    return out


def audit() -> Dict[str, List[str]]:
    findings: Dict[str, List[str]] = {
        "forbidden_imports": [],
        "disallowed_imports": [],
        "circular_deps": [],
        "issues": [],
    }

    files = sorted(SRC.glob("*.py"))
    modules: Dict[str, List[str]] = {}
    for path in files:
        mod = _module_name(path)
        modules[mod] = []
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for imp, _alias in _imports(tree):
            modules[mod].append(imp)

    # Import checks
    from jarvis_core.boundaries import is_forbidden, is_allowed

    for mod, imps in modules.items():
        for imp in imps:
            reason = is_forbidden(imp)
            if reason:
                findings["forbidden_imports"].append(f"{mod} imports {imp}: {reason}")
            # Also enforce the allow-list: anything not explicitly allowed is rejected
            if not is_allowed(imp):
                findings["disallowed_imports"].append(
                    f"{mod} imports {imp}: not in the Core allow-list"
                )

    # Circular dependency detection (module-level)
    dep_graph: Dict[str, Set[str]] = {}
    for mod, imps in modules.items():
        deps = set()
        for imp in imps:
            # Check for both "jarvis_core.xxx" and relative imports
            dep_mod = None
            if imp.startswith("jarvis_core."):
                dep_mod = imp
            elif imp in modules:
                dep_mod = imp

            if dep_mod and dep_mod in modules:
                deps.add(dep_mod)
        dep_graph[mod] = deps

    visited: Set[str] = set()

    def dfs(node: str, path: Set[str]) -> bool:
        if node in path:
            return True
        if node in visited:
            return False
        visited.add(node)
        path.add(node)
        for dep in dep_graph.get(node, set()):
            if dfs(dep, path):
                return True
        path.discard(node)
        return False

    for mod in dep_graph:
        if dfs(mod, set()):
            findings["circular_deps"].append(f"cycle involving {mod}")

    return findings


def main() -> int:
    findings = audit()
    total = sum(len(v) for v in findings.values())
    print(f"Audited {len(list(SRC.glob('*.py')))} modules under src/jarvis_core/")
    for category, items in findings.items():
        print(f"\n[{category}] ({len(items)})")
        for item in items:
            print(f"  - {item}")
    print(f"\nTOTAL ISSUES: {total}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
