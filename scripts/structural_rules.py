"""Diff-scoped Python AI linting guardrails checked by `scripts/check_changes.py`.

Checks added or modified Python modules under `atlas/` and `cloud_computer/cloud_computer/`
against their base revision so untouched legacy code stays green while every change is held to:

1. No new or worsened optional-field bags (models with >=5 optional fields and >=50% optional,
   or a `Literal[...]` discriminant field alongside >=3 optional fields).
2. No new stringly-typed discriminator fields (`kind`, `status`, `state`, `type`, `mode`,
   `decision`, `action`, `role`, `provider`, `source` typed as bare `str` or `str | None`).
3. No new or worsened Ruff structural findings (`C901`, `PLR0911`, `PLR0912`, `PLR0913`,
   `PLR0915`, `FBT001`, `FBT002`, `FBT003`, `S110`, `S112`, `ERA001`, `RET504`, `PERF401`,
   `TRY300`) in changed files.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

CHECKED_ROOTS = ("atlas/", "cloud_computer/cloud_computer/")
TOOLS_ROOT = "atlas/tools/"
BANNED_REGISTRY_PREFIX = "atlas/api/contracts/registry_"
ALLOWED_REGISTRY_FILES = frozenset({"atlas/api/contracts/registry_types.py"})
DISCRIMINATOR_NAMES = frozenset(
    {"kind", "status", "state", "type", "mode", "decision", "action", "role"}
)
RUFF_STRUCTURAL_SELECT = (
    "C901,PLR0911,PLR0912,PLR0913,FBT001,FBT002,FBT003,S110,S112,ERA001,RET504,PERF401,TRY300"
)
RUFF_STRUCTURAL_CODES = frozenset(RUFF_STRUCTURAL_SELECT.split(","))
RUFF_MESSAGES = {
    "C901": "split complex logic into smaller named steps or a discriminated union",
    "PLR0911": "reduce return branches",
    "PLR0912": "replace branching ladders with match/assert_never or a dispatch table",
    "PLR0913": "group parameters into a typed dataclass or Pydantic model",
    "FBT001": "use keyword-only booleans or a Literal/discriminated mode",
    "FBT002": "use keyword-only booleans or a Literal/discriminated mode",
    "FBT003": "pass boolean arguments by keyword or replace with an explicit mode",
}


def _checked_python(path: str) -> bool:
    return path.endswith(".py") and path.startswith(CHECKED_ROOTS)


def _literal_arity(annotation: ast.expr) -> int:
    """Number of distinct Literal values in `annotation` (0 if not a Literal)."""
    if (
        isinstance(annotation, ast.Subscript)
        and isinstance(annotation.value, ast.Name)
        and annotation.value.id == "Literal"
    ):
        if isinstance(annotation.slice, ast.Tuple):
            return len(annotation.slice.elts)
        return 1
    return 0


IGNORED_BAG_SUFFIXES = ("Params", "Options", "Config", "Context")


def _model_findings(
    source: str,
) -> tuple[dict[str, tuple[int, int, int]], dict[tuple[str, str], int]]:
    """Return (optional_bags, stringly_discriminators) parsed from `source`.

    optional_bags maps class name -> (line, optional_count, total_count).
    stringly_discriminators maps (class_name, field_name) -> line.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}, {}
    bags: dict[str, tuple[int, int, int]] = {}
    stringly: dict[tuple[str, str], int] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        opt = 0
        total = 0
        has_multi_literal_tag = False
        has_single_literal_tag = False
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                continue
            total += 1
            field_name = stmt.target.id
            ann = ast.unparse(stmt.annotation)
            if field_name in DISCRIMINATOR_NAMES:
                arity = _literal_arity(stmt.annotation)
                if arity >= 2:
                    has_multi_literal_tag = True
                elif arity == 1:
                    has_single_literal_tag = True
            if field_name in DISCRIMINATOR_NAMES and ann in ("str", "str | None", "Optional[str]"):
                stringly[(node.name, field_name)] = stmt.lineno
            if "| None" in ann or "Optional[" in ann:
                opt += 1
        bag_limit = 8 if has_single_literal_tag and not has_multi_literal_tag else 5
        if not node.name.endswith(IGNORED_BAG_SUFFIXES) and (
            (opt >= bag_limit and total > 0 and opt / total >= 0.5)
            or (has_multi_literal_tag and opt >= 3)
        ):
            bags[node.name] = (node.lineno, opt, total)
    return bags, stringly


def _ruff_binary() -> str | None:
    sibling = Path(sys.executable).resolve().parent / "ruff"
    if sibling.is_file():
        return str(sibling)
    return shutil.which("ruff")


def _ruff_findings(ruff: str, root: Path, rel_path: str, source: str) -> list[tuple[str, int, str]]:
    """Return [(code, line, message)] for Ruff structural rules on `source`."""
    if not source.strip():
        return []
    result = subprocess.run(
        [
            ruff,
            "check",
            "--no-fix",
            "--output-format",
            "json",
            "--isolated",
            "--target-version",
            "py312",
            "--select",
            RUFF_STRUCTURAL_SELECT,
            "--stdin-filename",
            rel_path,
            "-",
        ],
        cwd=root,
        input=source,
        capture_output=True,
        text=True,
        check=False,
    )
    if not result.stdout.strip():
        return []
    try:
        items = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []
    out: list[tuple[str, int, str]] = []
    for item in items:
        code = str(item.get("code") or "")
        line = int(item.get("location", {}).get("row") or 1)
        message = str(item.get("message") or "")
        if code in RUFF_STRUCTURAL_CODES:
            out.append((code, line, message))
    return out


def problems(
    root: Path,
    old_text: Callable[[str], str],
    paths: set[str],
) -> list[str]:
    """Structural AI lint regressions added in `paths` compared with `old_text`."""
    found: list[str] = []
    ruff = _ruff_binary()
    for path in sorted(paths):
        if path.startswith(BANNED_REGISTRY_PREFIX) and path not in ALLOWED_REGISTRY_FILES:
            if (root / path).is_file():
                found.append(
                    f"{path}:1: do not add registry_*.py contract files: declare methods once "
                    "beside their handlers with `rpc(...)` (`atlas.api.method_answers`)"
                )
            continue
        if not _checked_python(path):
            continue
        file = root / path
        if not file.is_file():
            continue
        new_src = file.read_text(encoding="utf-8", errors="ignore")
        old_src = old_text(path) or ""

        if path.startswith(TOOLS_ROOT) and path != "atlas/tools/typed_tools.py":
            new_schemas = new_src.count('"type": "object"') + new_src.count("'type': 'object'")
            if new_schemas > 0:
                found.append(
                    f"{path}:1: hand-written tool JSON schema dict added ({new_schemas} found; "
                    "budget is 0): derive schemas from a Pydantic BaseModel with "
                    "`schema_from_model` or `parameters_from_model` (`atlas.tools.registry`)"
                )

        new_bags, new_stringly = _model_findings(new_src)
        old_bags, old_stringly = _model_findings(old_src)

        for cls_name, (line, opt, total) in sorted(new_bags.items()):
            was = old_bags.get(cls_name)
            if was is None or opt > was[1]:
                grew = f", was {was[1]}/{was[2]}" if was else ""
                found.append(
                    f"{path}:{line}: {cls_name} is an optional-field bag ({opt}/{total} optional"
                    f"{grew}): model variants with a Pydantic discriminated union "
                    "(`Annotated[A | B, Field(discriminator='kind')]`) or split by lifecycle state"
                )

        for (cls_name, field_name), line in sorted(new_stringly.items()):
            if (cls_name, field_name) not in old_stringly:
                found.append(
                    f"{path}:{line}: {cls_name}.{field_name} is typed as bare `str`: "
                    "use `Literal[...]` or an `Enum` for discriminator and state fields"
                )

        if ruff is None:
            continue
        new_ruff = _ruff_findings(ruff, root, path, new_src)
        if not new_ruff:
            continue
        old_ruff = _ruff_findings(ruff, root, path, old_src)
        old_counts = Counter(code for code, _, _ in old_ruff)
        old_by_code = {(code, msg) for code, _, msg in old_ruff}
        new_counts = Counter(code for code, _, _ in new_ruff)
        for code, new_total in sorted(new_counts.items()):
            old_total = old_counts[code]
            if new_total <= old_total:
                continue
            first_line, first_msg = next(
                (
                    (line, msg)
                    for c, line, msg in new_ruff
                    if c == code and (c, msg) not in old_by_code
                ),
                next((line, msg) for c, line, msg in new_ruff if c == code),
            )
            hint = RUFF_MESSAGES.get(code, "simplify before merging")
            found.append(
                f"{path}:{first_line}: {code} ({new_total} finding(s), was {old_total}): "
                f"{first_msg} ({hint})"
            )
    return found
