"""Checks that `.claude/skills/verify-atlas/features/` stays aligned with the driver and repo:
every feature file is indexed in `features/README.md`, relative Markdown links resolve, every
`$V <command>` and `--fixture <name>` matches `atlas-verify.mjs` and `fixture-modes.mjs`, and
cited repository paths exist on disk.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

VERIFY_DIR = ".claude/skills/verify-atlas"
FEATURES_DIR = f"{VERIFY_DIR}/features"
DRIVER_FILE = f"{VERIFY_DIR}/atlas-verify.mjs"
FIXTURE_FILE = f"{VERIFY_DIR}/fixture-modes.mjs"

# Commands handled by the Linux container wrapper (`infra/verify-linux/verify`).
WRAPPER_COMMANDS = frozenset({"exec"})
# Build or eval outputs that only exist after running a build or eval locally.
GENERATED_PREFIXES = (
    "desktop/out",
    "desktop/dist",
    "desktop/native/mac/.build",
    "evals/",
)

_CASE = re.compile(r'case\s+"([a-z][a-z0-9-]*)":')
_FIXTURES_BLOCK = re.compile(r"export\s+const\s+FIXTURES\s*=\s*\{(.*?)\};", re.DOTALL)
_FIXTURE_KEY = re.compile(r"""^\s*(?:"([a-z0-9-]+)"|'([a-z0-9-]+)'|([a-z0-9-]+))\s*:""", re.M)
_CMD_USE = re.compile(r"\$V\s+([a-z][a-z0-9-]*)\b")
_FIXTURE_USE = re.compile(r"--fixture\s+([a-z0-9-]+)\b")
_REL_LINK = re.compile(r"\[[^\]]+\]\((\.\.?/[^)#\s]+)\)")
_REPO_PATH = re.compile(
    r"`((?:atlas|desktop|scripts|infra|docs|formal|cloud_computer)/[A-Za-z0-9_./-]+)`"
)


def _valid_commands(root: Path) -> set[str]:
    driver = root / DRIVER_FILE
    if not driver.is_file():
        return set()
    return set(_CASE.findall(driver.read_text(errors="ignore"))) | set(WRAPPER_COMMANDS)


def _valid_fixtures(root: Path) -> set[str]:
    modes = root / FIXTURE_FILE
    if not modes.is_file():
        return set()
    match = _FIXTURES_BLOCK.search(modes.read_text(errors="ignore"))
    if not match:
        return set()
    return {
        next(group for group in groups if group) for groups in _FIXTURE_KEY.findall(match.group(1))
    }


def problems(root: Path) -> list[str]:
    """Every drift problem in `.claude/skills/verify-atlas/features/`."""
    features_dir = root / FEATURES_DIR
    if not features_dir.is_dir():
        return []
    readme = features_dir / "README.md"
    readme_text = readme.read_text(errors="ignore") if readme.is_file() else ""
    commands = _valid_commands(root)
    fixtures = _valid_fixtures(root)
    found: list[str] = []

    feature_files = sorted(features_dir.glob("*.md"))
    for path in feature_files:
        rel = path.relative_to(root).as_posix()
        if path.name != "README.md" and path.name not in readme_text:
            found.append(f"{rel}:1: not listed in {FEATURES_DIR}/README.md: add a row to its table")
        for lineno, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
            for match in _REL_LINK.finditer(line):
                target = match.group(1)
                if not (path.parent / target).resolve().exists():
                    found.append(f"{rel}:{lineno}: broken link `{target}`: target does not exist")
            if commands:
                for match in _CMD_USE.finditer(line):
                    cmd = match.group(1)
                    if cmd not in commands:
                        found.append(
                            f"{rel}:{lineno}: unknown verify-atlas command `{cmd}`: "
                            f"update it to a command in {DRIVER_FILE}"
                        )
            if fixtures:
                for match in _FIXTURE_USE.finditer(line):
                    fixture = match.group(1)
                    if fixture not in fixtures:
                        found.append(
                            f"{rel}:{lineno}: unknown --fixture `{fixture}`: "
                            f"update it to a fixture in {FIXTURE_FILE}"
                        )
            for match in _REPO_PATH.finditer(line):
                cited = match.group(1).rstrip(".,:)")
                if any(token in cited for token in ("*", "<", ">", "{", "}", "...")):
                    continue
                if cited.startswith(GENERATED_PREFIXES):
                    continue
                if not (root / cited).exists():
                    found.append(f"{rel}:{lineno}: `{cited}` does not exist in this repository")
    return found


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    found = problems(root)
    for problem in found:
        print(problem)
    if found:
        print(f"check_verify_features: {len(found)} problem(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
