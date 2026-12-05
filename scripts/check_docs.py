"""Naming and reference rules that keep parallel worktrees from colliding.

ADRs and migrations are never numbered in sequence, and every reference to an ADR or spec
(docs/adr, docs/specs) points at a file that exists; a glob over them names no one file. The atomic
batch manifest is the only non-SQL file allowed in migrations. A guide's topic file
(`docs/guides/`) is named in some guide's map, and every reference to one outside `.scratch/`
points at a file that exists, so detail moved out of a guide stays reachable from it.
Run with no arguments to check every file git knows about.
"""

import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ADR_DIR = "docs/adr/"
MIGRATIONS_DIR = "atlas/store/migrations/"
ADR_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
MIGRATION_NAME = re.compile(r"\d{12}_[a-z0-9]+(?:_[a-z0-9]+)*\.sql")
SPECS_DIR = "docs/specs/"
RECORD_REFERENCE = re.compile(r"docs/(?:adr|specs)/[A-Za-z0-9_.-]*[A-Za-z0-9](?![\w.-]*\*)")
TOPICS_DIR = "docs/guides/"
# This repo's path, not another site's address that happens to hold one ("…/docs/guides/x.md").
TOPIC_REFERENCE = re.compile(r"(?<![\w./-])docs/guides/[A-Za-z0-9_/.-]*\.md")
GUIDE = "AGENTS.md"
UNNAMED_TOPIC = (
    "no guide's map names this topic file: add a line for it to the map of the AGENTS.md whose "
    "area it covers"
)
MISSING_TOPIC = "point it at the topic's new file, or at its guide's map"
# Skill examples and this checker's own tests name ADRs that deliberately don't exist.
UNCHECKED_REFERENCES = (".claude/", "tests/scripts/")
# Notes record what was so when written, and a topic file split since then no longer exists.
UNCHECKED_TOPIC_REFERENCES = (".scratch/",)


def problems(root: Path, files: Iterable[Path]) -> list[str]:
    files = list(files)
    return _file_problems(root, files) + _unnamed_topics(root, files)


def changed_problems(root: Path, files: Iterable[Path], changed: Iterable[str]) -> list[str]:
    """`problems` for a change to the paths `changed` among `files` (every file): a file the
    change left alone can only go wrong by pointing at an ADR or topic file the change took away,
    so it is read only when the change removed or moved one."""
    files = list(files)
    changed = set(changed)
    removed = any(
        path.startswith((ADR_DIR, SPECS_DIR, TOPICS_DIR)) and not (root / path).exists()
        for path in changed
    )
    read = (
        files
        if removed
        else [path for path in files if path.relative_to(root).as_posix() in changed]
    )
    return _file_problems(root, read) + _unnamed_topics(root, files)


def _file_problems(root: Path, files: Iterable[Path]) -> list[str]:
    found: list[str] = []
    for path in sorted(files):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(ADR_DIR):
            found += _adr_problems(rel, path)
        if (
            rel.startswith(MIGRATIONS_DIR)
            and rel != MIGRATIONS_DIR + "batches.json"
            and not MIGRATION_NAME.fullmatch(path.name)
        ):
            found.append(f"{rel}: migration names are YYYYMMDDHHMM_slug.sql")
        if not rel.startswith(UNCHECKED_REFERENCES):
            found += _reference_problems(root, rel, path)
    return found


def _unnamed_topics(root: Path, files: Iterable[Path]) -> list[str]:
    paths = [path.relative_to(root).as_posix() for path in files]
    named = {
        name
        for rel in paths
        if rel.rsplit("/", 1)[-1] == GUIDE
        for name in TOPIC_REFERENCE.findall((root / rel).read_text(errors="ignore"))
    }
    return [
        f"{rel}: {UNNAMED_TOPIC}"
        for rel in sorted(paths)
        if rel.startswith(TOPICS_DIR) and rel.endswith(".md") and rel not in named
    ]


def _adr_problems(rel: str, path: Path) -> list[str]:
    if not ADR_NAME.fullmatch(path.name):
        return [f"{rel}: ADR names are YYYY-MM-DD-slug.md"]
    if not path.read_text().startswith("# "):
        return [f"{rel}: first line must be '# <title>'"]
    return []


def _reference_problems(root: Path, rel: str, path: Path) -> list[str]:
    text = path.read_text(errors="ignore")
    lines = list(enumerate(text.splitlines(), start=1))
    return [
        f"{rel}:{number}: {name} does not exist"
        for number, line in lines
        for name in RECORD_REFERENCE.findall(line)
        if not (root / name).is_file()
    ] + [
        f"{rel}:{number}: {name} does not exist: {MISSING_TOPIC}"
        for number, line in lines
        for name in TOPIC_REFERENCE.findall(line)
        if not rel.startswith(UNCHECKED_TOPIC_REFERENCES) and not (root / name).is_file()
    ]


def repo_files(root: Path) -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    ).stdout.splitlines()
    return [root / name for name in listed if (root / name).is_file()]


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    found = problems(root, repo_files(root))
    for problem in found:
        print(problem)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
