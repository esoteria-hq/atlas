"""Dead-code checks for the Python engine: unimported modules under `atlas/` (whole tree), and
newly added public top-level functions or classes with no caller outside their defining file
(changed files since `origin/main`).
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Callable
from pathlib import Path

SCAN_DIRS = ("atlas", "tests", "scripts", "evals", "infra", ".claude", "cloud_computer")
# Tools under atlas/tools/ are discovered by folder (tests/tools/test_tools_found_by_folder.py).
DYNAMIC_PREFIXES = ("atlas/tools/",)
SKIP_ADDED_PREFIXES = ("atlas/api/contracts/", "atlas/tools/")
_ATLAS_DOTTED = re.compile(r"\batlas(?:\.[A-Za-z_]\w*)+")
_IDENT = re.compile(r"\b[A-Za-z_]\w*\b")
_FROM_ATLAS = re.compile(
    r"(?m)^[ \t]*from[ \t]+(atlas(?:\.[A-Za-z_]\w*)*)[ \t]+import[ \t]+"
    r"(?:\(([^)]*)\)|([^\n#\\]+))"
)
_CONTINUED_FROM_ATLAS = re.compile(r"(?m)^[ \t]*from[ \t]+atlas\b[^\n]*\\$")
_RELATIVE_FROM = re.compile(r"(?m)^[ \t]*from[ \t]+\.")
_IMPORT_TARGET = re.compile(r"\b([A-Za-z_]\w*)(?:[ \t]+as[ \t]+[A-Za-z_]\w*)?")


def _python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for folder in SCAN_DIRS:
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts or "__pycache__" in path.parts:
                continue
            files.append(path)
    return sorted(files)


def _ast_imports(text: str, pkg_parts: tuple[str, ...], refs: set[str]) -> None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                refs.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base_mod = node.module or ""
            if node.level > 0:
                up = len(pkg_parts) - (node.level - 1)
                prefix = ".".join(pkg_parts[: max(0, up)])
                full = f"{prefix}.{base_mod}" if prefix and base_mod else (prefix or base_mod)
            else:
                full = base_mod
            if full:
                refs.add(full)
                for alias in node.names:
                    refs.add(f"{full}.{alias.name}")


def _referenced_modules(root: Path, py_files: list[Path]) -> set[str]:
    """Every dotted module or symbol path referenced by imports or `atlas.*` string literals."""
    refs: set[str] = set()
    atlas_root = root / "atlas"
    for path in py_files:
        text = path.read_text(errors="ignore")
        in_atlas = path.is_relative_to(atlas_root)
        if "atlas" in text:
            refs.update(_ATLAS_DOTTED.findall(text))
        needs_ast = (in_atlas and bool(_RELATIVE_FROM.search(text))) or (
            "from" in text and "atlas" in text and bool(_CONTINUED_FROM_ATLAS.search(text))
        )
        if needs_ast:
            rel_parts = path.relative_to(root).with_suffix("").parts
            _ast_imports(text, rel_parts[:-1], refs)
            continue
        if "from" in text and "atlas" in text:
            for match in _FROM_ATLAS.finditer(text):
                base_mod = match.group(1)
                refs.add(base_mod)
                names_part = match.group(2) if match.group(2) is not None else match.group(3)
                if names_part:
                    for item in names_part.split(","):
                        if name_match := _IMPORT_TARGET.search(item):
                            refs.add(f"{base_mod}.{name_match.group(1)}")
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        refs.update(_ATLAS_DOTTED.findall(pyproject.read_text(errors="ignore")))
    return refs


def unimported_modules(root: Path) -> list[str]:
    """Every `.py` module under `atlas/` with zero imports or dotted references in the repo."""
    atlas_dir = root / "atlas"
    if not atlas_dir.is_dir():
        return []
    py_files = _python_files(root)
    refs = _referenced_modules(root, py_files)
    # Build prefix index so `atlas.a.b` marks `atlas.a` referenced too.
    referenced_prefixes: set[str] = set()
    for ref in refs:
        parts = ref.split(".")
        for end in range(1, len(parts) + 1):
            referenced_prefixes.add(".".join(parts[:end]))

    problems: list[str] = []
    for path in sorted(atlas_dir.rglob("*.py")):
        if path.name in ("__init__.py", "__main__.py"):
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith(DYNAMIC_PREFIXES):
            continue
        mod = path.relative_to(root).with_suffix("").as_posix().replace("/", ".")
        if mod not in referenced_prefixes:
            problems.append(
                f"{rel}:1: module `{mod}` is not imported anywhere: wire it in or delete it"
            )
    return problems


def _public_top_level_defs(source: str) -> dict[str, int]:
    """Un-decorated public top-level functions and classes mapped to their line numbers."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    exported_all: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "__all__"
                    and isinstance(node.value, (ast.List, ast.Tuple, ast.Set))
                ):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            exported_all.add(elt.value)
    found: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.startswith("_") or node.decorator_list or node.name in exported_all:
                continue
            found[node.name] = node.lineno
    return found


def unused_added_definitions(
    root: Path, old_text: Callable[[str], str], changed: set[str]
) -> list[str]:
    """Each public top-level function or class added to an `atlas/` module that no other file in
    the repo references (and that isn't called inside its own module)."""
    candidates: list[tuple[str, str, int]] = []
    for rel in sorted(changed):
        if not rel.startswith("atlas/") or not rel.endswith(".py"):
            continue
        if rel.startswith(SKIP_ADDED_PREFIXES):
            continue
        path = root / rel
        if not path.is_file() or path.name in ("__init__.py", "__main__.py"):
            continue
        now_defs = _public_top_level_defs(path.read_text(errors="ignore"))
        was_defs = _public_top_level_defs(old_text(rel))
        for name, lineno in sorted(now_defs.items(), key=lambda item: item[1]):
            if name not in was_defs:
                candidates.append((rel, name, lineno))
    if not candidates:
        return []

    wanted = {name for _, name, _ in candidates}
    other_file_hits: dict[str, set[str]] = {name: set() for name in wanted}
    for path in _python_files(root):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(errors="ignore")
        for token in wanted.intersection(_IDENT.findall(text)):
            other_file_hits[token].add(rel)

    problems: list[str] = []
    for rel, name, lineno in candidates:
        callers = other_file_hits[name] - {rel}
        if not callers:
            # Allow helpers used elsewhere inside their own module only if marked private (`_name`).
            problems.append(
                f"{rel}:{lineno}: `{name}` is not referenced outside `{rel}`: "
                "use it from another module, mark it private with a leading `_`, or delete it"
            )
    return problems


def check_repo(root: Path, base: str | None = None) -> list[str]:
    """Run both whole-tree orphan module detection and changed-file unused-definition checks."""
    found = unimported_modules(root)
    import check_changes

    repo = check_changes.Repo(root)
    resolved = base or repo.base()
    if resolved is not None:
        changed = set(repo.git("diff", "--name-only", "--no-renames", resolved).splitlines())
        untracked = set(repo.git("ls-files", "--others", "--exclude-standard").splitlines())
        found += unused_added_definitions(
            root, lambda path: repo.old_text(resolved, path), changed | untracked
        )
    return found


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    found = check_repo(root)
    for problem in found:
        print(problem)
    if found:
        print(f"check_dead_code: {len(found)} problem(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
