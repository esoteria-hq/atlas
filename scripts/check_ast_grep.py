"""Run Atlas's declarative `ast-grep` structural lint rules and rule self-tests."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_PATHS = ("atlas", "cloud_computer/cloud_computer", "desktop/src/renderer")


def ast_grep_binary() -> str:
    """Resolve the `ast-grep` executable installed in the active virtualenv or PATH."""
    sibling = Path(sys.executable).resolve().parent / "ast-grep"
    if sibling.is_file():
        return str(sibling)
    found = shutil.which("ast-grep")
    if found:
        return found
    raise SystemExit("check_ast_grep: `ast-grep` binary not found; run `uv sync`")


def run_rule_tests(root: Path) -> subprocess.CompletedProcess[str]:
    """Run `ast-grep test` against `sgconfig.yml`."""
    return subprocess.run(
        [ast_grep_binary(), "test", "--skip-snapshot-tests"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def run_scan(root: Path, paths: tuple[str, ...] = SCAN_PATHS) -> subprocess.CompletedProcess[str]:
    """Run `ast-grep scan` over `paths` under `root`."""
    existing = [path for path in paths if (root / path).exists()]
    if not existing:
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    return subprocess.run(
        [ast_grep_binary(), "scan", *existing],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    tested = run_rule_tests(ROOT)
    if tested.returncode != 0:
        sys.stdout.write(tested.stdout)
        sys.stderr.write(tested.stderr)
        return tested.returncode
    scanned = run_scan(ROOT)
    if scanned.returncode != 0:
        sys.stdout.write(scanned.stdout)
        sys.stderr.write(scanned.stderr)
        return scanned.returncode
    print("check_ast_grep: all rules tested and scanned clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
