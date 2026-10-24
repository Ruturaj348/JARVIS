"""Remove duplicated method definitions from ActivationComponent.

The previous session's repair inserted a second copy of eight methods
(_hide_sidebar, _show_sidebar, _toggle_sidebar, _activate_or_toggle,
_activate, _launch_request, _start_arrangement_monitor,
_stop_arrangement_monitor) at the end of the class. In Python the LAST
definition wins, so the inserted (mangled) copies shadow the originals.

This script keeps the FIRST definition of each duplicated method and drops
the later ones, restoring the original behaviour.
"""
import ast
from pathlib import Path

PATH = Path("src/jarvis_frontend/activation.py")
src = PATH.read_text(encoding="utf-8")
tree = ast.parse(src)

target = None
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "ActivationComponent":
        target = node
        break
if target is None:
    raise SystemExit("ActivationComponent not found")

# Collect method names that appear more than once
seen = {}
dupes = set()
for n in target.body:
    if isinstance(n, ast.FunctionDef):
        if n.name in seen:
            dupes.add(n.name)
        else:
            seen[n.name] = n

print("Duplicated methods:", sorted(dupes))

lines = src.splitlines(keepends=True)
# For each duplicated method, find the SECOND+ occurrence and mark for removal
remove_ranges = []
seen_names = {}
for n in target.body:
    if isinstance(n, ast.FunctionDef):
        if n.name in seen_names:
            # Remove this definition (from its decorator/def start to the end of
            # the last statement).
            start = n.lineno - 1
            if n.decorator_list:
                start = min(d.lineno for d in n.decorator_list) - 1
            end = n.end_lineno  # inclusive
            remove_ranges.append((start, end))
            print(f"  removing {n.name} lines {start+1}-{end}")
        else:
            seen_names[n.name] = n

keep = []
i = 0
removal = set()
for start, end in remove_ranges:
    removal.update(range(start, end))
for idx, line in enumerate(lines):
    if idx not in removal:
        keep.append(line)

PATH.write_text("".join(keep), encoding="utf-8")
print("Rewrote", PATH)

# Verify
tree2 = ast.parse(PATH.read_text(encoding="utf-8"))
for node in ast.walk(tree2):
    if isinstance(node, ast.ClassDef) and node.name == "ActivationComponent":
        import collections
        names = [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
        d = [k for k, v in collections.Counter(names).items() if v > 1]
        print(f"After: {len(names)} methods, duplicates: {d}")