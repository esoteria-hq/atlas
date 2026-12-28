"""Hold each formal model to the code it describes: `scripts/formal.py covers` compares the hash
of every covered piece of code with the one in the model's `covers.json`."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path


def _python_member(text: str, tree: ast.Module, path: str, name: str) -> str:
    scope: list[ast.stmt] = tree.body
    *outer, last = name.split(".")
    for part in outer:
        [found] = [n for n in scope if isinstance(n, ast.ClassDef) and n.name == part]
        scope = found.body
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    matches = [n for n in scope if isinstance(n, functions) and n.name == last]
    if len(matches) != 1:
        raise LookupError(f"{path} has no single {name}")
    segment = ast.get_source_segment(text, matches[0])
    assert segment is not None
    return segment


def covered_source(
    root: Path,
    path: str,
    name: str,
    *,
    _parsed: dict[str, tuple[str, ast.Module | None]] | None = None,
) -> str:
    """The source of `name` in `path` (a function, or Class.method), or the whole file for '*'."""
    cached = _parsed.get(path) if _parsed is not None else None
    text = cached[0] if cached is not None else (root / path).read_text()
    if name == "*":
        if _parsed is not None and cached is None:
            _parsed[path] = (text, None)
        return text
    if not path.endswith(".py"):
        if _parsed is not None and cached is None:
            _parsed[path] = (text, None)
        return _typescript_member(text, path, name)
    tree = cached[1] if cached is not None and cached[1] is not None else ast.parse(text)
    if _parsed is not None:
        _parsed[path] = (text, tree)
    return _python_member(text, tree, path, name)


def _typescript_member(text: str, path: str, name: str) -> str:
    cls, method = name.split(".")
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(rf"export class {cls}\b", line)]
    modifiers = r"(?:(?:private|public|protected|static|async|readonly)\s+)*"
    head = re.compile(rf"^(\s+){modifiers}{method}[<(]")
    for i in range(starts[0] + 1, len(lines)) if len(starts) == 1 else ():
        if lines[i].startswith("}"):
            break
        if found := head.match(lines[i]):
            end = lines.index(f"{found[1]}}}", i)
            return "\n".join(lines[i : end + 1])
    raise LookupError(f"{path} has no single {name}")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def stale(
    root: Path,
    covers: dict[str, dict[str, str]],
    *,
    _parsed: dict[str, tuple[str, ast.Module | None]] | None = None,
) -> list[str]:
    """Each covered piece of code whose source no longer has its recorded hash."""
    parsed = _parsed if _parsed is not None else {}
    found: list[str] = []
    for path, names in covers.items():
        for name, recorded in names.items():
            try:
                now = digest(covered_source(root, path, name, _parsed=parsed))
            except (OSError, LookupError, ValueError):
                now = None
            if now != recorded:
                found.append(f"{path} {name}")
    return found


def check_covers(root: Path, *, update: bool) -> bool:
    ok = True
    parsed: dict[str, tuple[str, ast.Module | None]] = {}
    for record in sorted((root / "formal").glob("*/covers.json")):
        data = json.loads(record.read_text())
        changed = stale(root, data["covers"], _parsed=parsed)
        if update:
            data["covers"] = {
                path: {
                    name: digest(covered_source(root, path, name, _parsed=parsed)) for name in names
                }
                for path, names in data["covers"].items()
            }
            data["sync"] = _head(root)
            record.write_text(json.dumps(data, indent=2) + "\n")
            continue
        for each in changed:
            ok = False
            print(
                f"formal: {each} changed since {record.parent.name}'s model last described it "
                f"(at {data['sync'][:9]}). Bring the model in line (/{data['skill']}, and "
                "/maintain-formal-verification-skill to change it), run `scripts/formal.py check "
                f"{record.parent.name}`, then `scripts/formal.py covers --update`."
            )
    return ok


def _head(root: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()
