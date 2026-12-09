"""Static checks for JS/MJS scripts outside desktop/ and Python scripts under .claude/."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def js_targets(root: Path = REPO) -> list[Path]:
    """Every root `scripts/*.mjs` and `cloud_computer/**/*.{js,mjs}` (excluding `node_modules`)."""
    found: list[Path] = sorted((root / "scripts").glob("*.mjs"))
    cloud = root / "cloud_computer"
    if cloud.is_dir():
        for ext in ("*.js", "*.mjs"):
            for path in sorted(cloud.rglob(ext)):
                if "node_modules" not in path.parts:
                    found.append(path)
    return found


def bun_lint_targets(root: Path = REPO) -> list[Path]:
    """Every ESM script outside desktop/ linted with `bun lint --deny-warnings`."""
    found: list[Path] = sorted((root / "scripts").glob("*.mjs"))
    worker = root / "cloud_computer" / "run_code" / "worker.mjs"
    if worker.is_file():
        found.append(worker)
    return found


def check_node_syntax(root: Path = REPO) -> list[str]:
    """Verify every JS/MJS file outside desktop/ parses cleanly under `node --check`."""
    node = shutil.which("node")
    if not node:
        return ["node is not installed in PATH"]
    failures: list[str] = []
    for path in js_targets(root):
        proc = subprocess.run(
            [node, "--check", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            rel = path.relative_to(root)
            failures.append(f"{rel}: {proc.stderr.strip() or proc.stdout.strip()}")
    return failures


def check_bun_lint(root: Path = REPO, *, required: bool = False) -> list[str]:
    """Run `bun lint --no-script --deny-warnings` on root `scripts/*.mjs` and `worker.mjs`."""
    bun = shutil.which("bun")
    if not bun:
        return ["bun is not installed in PATH"] if required else []
    targets = bun_lint_targets(root)
    if not targets:
        return []
    proc = subprocess.run(
        [bun, "lint", "--no-script", "--deny-warnings", *[str(p) for p in targets]],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return [proc.stdout.strip() or proc.stderr.strip() or "bun lint failed"]
    return []


def check_claude_ruff(root: Path = REPO) -> list[str]:
    """Run `ruff check` on `.claude/` Python scripts (excluded from root Pyright budget)."""
    claude_dir = root / ".claude"
    if not claude_dir.is_dir():
        return []
    ruff = shutil.which("ruff")
    cmd = [ruff] if ruff else ["uv", "run", "ruff"]
    proc = subprocess.run(
        [*cmd, "check", "--no-respect-gitignore", str(claude_dir)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return [proc.stdout.strip() or proc.stderr.strip() or "ruff check .claude/ failed"]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bun-lint-only",
        action="store_true",
        help="Only run required bun lint on root scripts/*.mjs and worker.mjs",
    )
    args = parser.parse_args(argv)

    failures: list[str] = []
    if args.bun_lint_only:
        failures.extend(check_bun_lint(REPO, required=True))
    else:
        failures.extend(check_node_syntax(REPO))
        failures.extend(check_bun_lint(REPO, required=False))
        failures.extend(check_claude_ruff(REPO))

    if failures:
        for line in failures:
            print(line, file=sys.stderr)
        return 1
    if args.bun_lint_only:
        print(f"check-extra-scripts: {len(bun_lint_targets(REPO))} ESM scripts lint clean")
    else:
        print(
            f"check-extra-scripts: {len(js_targets(REPO))} JS/MJS scripts parsed and "
            ".claude/ Python scripts lint clean"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
