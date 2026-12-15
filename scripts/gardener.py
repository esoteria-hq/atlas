"""Weekly Gardener audit: measures Atlas's concrete debt baselines (page effects, ownerless
background tasks, fixable desktop lint rules, polling exemptions, Python Any/cast/suppressions,
cloud_computer suppressions, Python structural debt, dead modules, and verify-atlas feature-map
drift) and outputs a Markdown or JSON report naming the highest-leverage small cleanup targets.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

import check_dead_code
import check_verify_features
import structural_rules

_JS_ENTRY = re.compile(r"""^\s{2}"([^"]+)":\s*(.*)""")
_ANY_TOKEN = re.compile(r"\bAny\b")
_CAST_CALL = re.compile(r"\bcast\s*\(")
_NOQA = re.compile(r"#\s*noqa:")
_PYRIGHT_IGNORE = re.compile(r"#\s*pyright:\s*ignore\[")


@dataclass(frozen=True)
class GardenerReport:
    page_effects_total: int
    page_effects_files: int
    page_effects_top: list[tuple[str, int]]
    ownerless_task_starts: int
    desktop_left_off_fixable: list[str]
    desktop_reads_again: int
    atlas_any_count: int
    atlas_cast_count: int
    atlas_noqa_count: int
    atlas_pyright_ignore_count: int
    cloud_computer_noqa_count: int
    cloud_computer_pyright_ignore_count: int
    python_optional_bags: int
    python_stringly_discriminators: int
    dead_python_modules: list[str]
    verify_feature_problems: list[str]


def _page_effects(root: Path) -> tuple[int, int, list[tuple[str, int]]]:
    file = root / "desktop/page-effects.json"
    if not file.is_file():
        return 0, 0, []
    data = cast("dict[str, Any]", json.loads(file.read_text()))
    files = cast("dict[str, int]", data.get("files", {}))
    ranked = sorted(files.items(), key=lambda item: (-item[1], item[0]))
    return sum(files.values()), len(files), ranked[:5]


def _ownerless_tasks(root: Path) -> int:
    file = root / "scripts/check_background_tasks.py"
    if not file.is_file():
        return 0
    tree = ast.parse(file.read_text())
    for node in tree.body:
        target = (
            node.target
            if isinstance(node, ast.AnnAssign)
            else node.targets[0]
            if isinstance(node, ast.Assign) and len(node.targets) == 1
            else None
        )
        value = node.value if isinstance(node, (ast.AnnAssign, ast.Assign)) else None
        if (
            isinstance(target, ast.Name)
            and target.id == "EXCEPTIONS"
            and isinstance(value, ast.Dict)
        ):
            total = 0
            for entry in value.values:
                if (
                    isinstance(entry, ast.Tuple)
                    and entry.elts
                    and isinstance(entry.elts[0], ast.Constant)
                    and isinstance(entry.elts[0].value, int)
                ):
                    total += entry.elts[0].value
            return total
    return 0


def _desktop_fixable_left_off(root: Path) -> list[str]:
    file = root / "desktop/lint/left-off.mjs"
    if not file.is_file():
        return []
    found: list[str] = []
    lines = file.read_text().splitlines()
    for i, line in enumerate(lines):
        match = _JS_ENTRY.match(line)
        if not match:
            continue
        rest = match.group(2)
        if not rest and i + 1 < len(lines):
            rest = lines[i + 1]
        if "to fix first" in rest:
            found.append(match.group(1))
    return sorted(found)


def _desktop_reads_again_count(root: Path) -> int:
    file = root / "desktop/lint/config.mjs"
    if not file.is_file():
        return 0
    lines = file.read_text().splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith("const READS_AGAIN = {")), None
    )
    if start is None:
        return 0
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("};")), len(lines))
    return sum(1 for line in lines[start + 1 : end] if _JS_ENTRY.match(line))


def _atlas_typing_and_suppressions(root: Path) -> tuple[int, int, int, int]:
    atlas_dir = root / "atlas"
    if not atlas_dir.is_dir():
        return 0, 0, 0, 0
    any_count = cast_count = noqa_count = pyright_count = 0
    for path in atlas_dir.rglob("*.py"):
        text = path.read_text(errors="ignore")
        any_count += len(_ANY_TOKEN.findall(text))
        cast_count += len(_CAST_CALL.findall(text))
        noqa_count += len(_NOQA.findall(text))
        pyright_count += len(_PYRIGHT_IGNORE.findall(text))
    return any_count, cast_count, noqa_count, pyright_count


def _cloud_computer_suppressions(root: Path) -> tuple[int, int]:
    cc_dir = root / "cloud_computer" / "cloud_computer"
    if not cc_dir.is_dir():
        return 0, 0
    noqa_count = pyright_count = 0
    for path in cc_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        noqa_count += len(_NOQA.findall(text))
        pyright_count += len(_PYRIGHT_IGNORE.findall(text))
    return noqa_count, pyright_count


def _python_structural_debt(root: Path) -> tuple[int, int]:
    bags_total = stringly_total = 0
    for rel_root in structural_rules.CHECKED_ROOTS:
        scan_dir = root / rel_root
        if not scan_dir.is_dir():
            continue
        for path in scan_dir.rglob("*.py"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            bags, stringly = structural_rules.model_findings(text)
            bags_total += len(bags)
            stringly_total += len(stringly)
    return bags_total, stringly_total


def collect(root: Path) -> GardenerReport:
    """Measure every tracked debt baseline and zero-tolerance check on `root`."""
    pe_total, pe_files, pe_top = _page_effects(root)
    any_c, cast_c, noqa_c, pyright_c = _atlas_typing_and_suppressions(root)
    cc_noqa_c, cc_pyright_c = _cloud_computer_suppressions(root)
    optional_bags, stringly_discriminators = _python_structural_debt(root)
    return GardenerReport(
        page_effects_total=pe_total,
        page_effects_files=pe_files,
        page_effects_top=pe_top,
        ownerless_task_starts=_ownerless_tasks(root),
        desktop_left_off_fixable=_desktop_fixable_left_off(root),
        desktop_reads_again=_desktop_reads_again_count(root),
        atlas_any_count=any_c,
        atlas_cast_count=cast_c,
        atlas_noqa_count=noqa_c,
        atlas_pyright_ignore_count=pyright_c,
        cloud_computer_noqa_count=cc_noqa_c,
        cloud_computer_pyright_ignore_count=cc_pyright_c,
        python_optional_bags=optional_bags,
        python_stringly_discriminators=stringly_discriminators,
        dead_python_modules=check_dead_code.unimported_modules(root),
        verify_feature_problems=check_verify_features.problems(root),
    )


def format_markdown(report: GardenerReport) -> str:
    """Render a concise Markdown report with concrete next cleanup slices."""
    lines = [
        "## Weekly Gardener report",
        "",
        "| Signal | Count |",
        "|---|---:|",
        f"| `desktop/page-effects.json` ({report.page_effects_files} files) "
        f"| {report.page_effects_total} |",
        f"| `check_background_tasks.py` ownerless starts | {report.ownerless_task_starts} |",
        f"| `desktop/lint/left-off.mjs` (`to fix first`) "
        f"| {len(report.desktop_left_off_fixable)} |",
        f"| `desktop/lint/config.mjs` `READS_AGAIN` files | {report.desktop_reads_again} |",
        f"| `atlas/` `Any` occurrences | {report.atlas_any_count} |",
        f"| `atlas/` `cast(` occurrences | {report.atlas_cast_count} |",
        f"| `atlas/` `# noqa:` suppressions | {report.atlas_noqa_count} |",
        f"| `atlas/` `# pyright: ignore[...]` suppressions | {report.atlas_pyright_ignore_count} |",
        f"| `cloud_computer/` `# noqa:` suppressions | {report.cloud_computer_noqa_count} |",
        f"| `cloud_computer/` `# pyright: ignore[...]` suppressions "
        f"| {report.cloud_computer_pyright_ignore_count} |",
        f"| Python optional-field bags (`structural_rules.py`) | {report.python_optional_bags} |",
        f"| Python stringly-typed discriminators (`structural_rules.py`) "
        f"| {report.python_stringly_discriminators} |",
        f"| Unimported Python modules (`atlas/`) | {len(report.dead_python_modules)} |",
        f"| `verify-atlas` feature-map drift problems | {len(report.verify_feature_problems)} |",
        "",
    ]
    if report.page_effects_top:
        lines.append("### Top `desktop/page-effects.json` targets")
        for path, count in report.page_effects_top:
            lines.append(f"- `{path}` ({count} effects)")
        lines.append("")
    if report.desktop_left_off_fixable:
        lines.append("### Fixable desktop lint rules (`desktop/lint/left-off.mjs`)")
        for rule in report.desktop_left_off_fixable[:10]:
            lines.append(f"- `{rule}`")
        lines.append("")
    if report.dead_python_modules or report.verify_feature_problems:
        lines.append("### Zero-tolerance issues")
        for item in report.dead_python_modules + report.verify_feature_problems:
            lines.append(f"- {item}")
        lines.append("")
    lines.append("Run `/gardener` in a worktree to pick one slice and open a small cleanup PR.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(__file__).resolve().parent.parent
    report = collect(root)
    if "--json" in args:
        print(json.dumps(asdict(report), indent=2))
    else:
        print(format_markdown(report), end="")
    if "--check" in args and (report.dead_python_modules or report.verify_feature_problems):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
