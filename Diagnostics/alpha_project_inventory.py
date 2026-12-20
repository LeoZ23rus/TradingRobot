from pathlib import Path
import ast
import re

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    "__pycache__",
    ".venv",
    "venv",
    "Archive",
}

print("=" * 70)
print("PROJECT ALPHA — PROJECT INVENTORY")
print("=" * 70)
print(f"Project root: {ROOT}")

python_files = []

for path in ROOT.rglob("*.py"):
    if any(part in SKIP_DIRS for part in path.parts):
        continue
    python_files.append(path)

print(f"\nPython files found: {len(python_files)}")

print("\n" + "=" * 70)
print("PYTHON IMPORT DEPENDENCIES")
print("=" * 70)

for path in sorted(python_files):
    try:
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
    except Exception as exc:
        print(f"\n[READ ERROR] {path.relative_to(ROOT)}: {exc}")
        continue

    imports = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                imports.append(item.name)

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)

    if imports:
        print(f"\n{path.relative_to(ROOT)}")
        for name in sorted(set(imports)):
            print(f"  -> {name}")

print("\n" + "=" * 70)
print("PROJECT FILE REFERENCES")
print("=" * 70)

reference_pattern = re.compile(
    r"""['"]([^'"]+\.(?:csv|json|txt|log|lua|py))['"]""",
    re.IGNORECASE
)

for path in sorted(python_files):
    try:
        source = path.read_text(encoding="utf-8-sig")
    except Exception:
        continue

    matches = sorted(set(reference_pattern.findall(source)))

    if matches:
        print(f"\n{path.relative_to(ROOT)}")
        for name in matches:
            print(f"  -> {name}")

print("\n" + "=" * 70)
print("INVENTORY COMPLETE")
print("No files were moved, changed, or deleted.")
print("=" * 70)