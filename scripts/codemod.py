"""Run Atlas's reusable `ast-grep` AST codemod recipes (`scripts/codemods/*.yml`).

Usage:
    uv run python scripts/codemod.py list
    uv run python scripts/codemod.py dry-run <recipe> [paths...]
    uv run python scripts/codemod.py apply <recipe> [paths...]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import check_ast_grep

ROOT = Path(__file__).resolve().parent.parent
CODEMODS_DIR = ROOT / "scripts" / "codemods"


def list_codemods(directory: Path = CODEMODS_DIR) -> list[str]:
    """Sorted recipe names under `scripts/codemods/`."""
    if not directory.is_dir():
        return []
    return sorted(path.stem for path in directory.glob("*.yml"))


def run_codemod(
    recipe: str,
    paths: list[str],
    *,
    apply: bool,
    root: Path = ROOT,
    codemods_dir: Path = CODEMODS_DIR,
) -> subprocess.CompletedProcess[str]:
    """Execute one codemod recipe in dry-run or `--update-all` mode."""
    rule_file = codemods_dir / f"{recipe}.yml"
    if not rule_file.is_file():
        available = ", ".join(list_codemods(codemods_dir)) or "(none)"
        raise SystemExit(f"codemod: unknown recipe `{recipe}` (available: {available})")
    cmd = [check_ast_grep.ast_grep_binary(), "scan", "--rule", str(rule_file)]
    if apply:
        cmd.append("--update-all")
    cmd.extend(paths or ["."])
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Atlas ast-grep codemod recipes.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List available codemod recipes.")
    for name in ("dry-run", "apply"):
        cmd = sub.add_parser(name, help=f"{name} a codemod recipe.")
        cmd.add_argument("recipe", help="Recipe name from `scripts/codemods/`.")
        cmd.add_argument("paths", nargs="*", help="Target files or directories.")
    args = parser.parse_args(argv)

    if args.command == "list":
        for name in list_codemods():
            print(name)
        return 0
    result = run_codemod(args.recipe, args.paths, apply=args.command == "apply")
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
