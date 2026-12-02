"""The test files that may still expect what this change removed: run them before pushing.

Running only the tests of the files a change touched misses tests elsewhere that pin the old
wording (a prompt line, a card label) or call a renamed function; CI finds those a round later.
This lists the test files that mention a run of four words, or a function or class name, that
the change removed from a file and that file no longer contains, beside the tests it touched.

    uv run python scripts/affected_tests.py      prints a scripts/test.sh line and a desktop line
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from check_changes import Repo

ROOT = Path(__file__).resolve().parent.parent
TEST_DIRS = ("tests", "desktop/tests")
WORDS = 4
TOKEN = re.compile(r"\S+")
DEFINITION = re.compile(r"\b(?:def|class|function|const|interface|type)\s+([A-Za-z_]\w{5,})")


def _removed(repo: Repo, revs: list[str]) -> dict[str, list[str]]:
    """Each changed non-test file's removed lines, by the path it has now: a moved file is compared
    with where it was, so only what changed in it is removed."""
    removed: dict[str, list[str]] = {}
    path = old = ""
    diff = repo.git("diff", "--unified=0", "--no-color", "--find-renames", "--no-ext-diff", *revs)
    for line in diff.splitlines():
        if line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else ""
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else old
        elif line.startswith("-") and path and not path.startswith(TEST_DIRS):
            removed.setdefault(path, []).append(line[1:])
    return removed


def _gone(line: str, now: str) -> set[str]:
    """Runs of words and defined names in a removed line that its file no longer contains."""
    found: set[str] = set()
    tokens = list(TOKEN.finditer(line))
    for start in range(len(tokens) - WORDS + 1):
        run = line[tokens[start].start() : tokens[start + WORDS - 1].end()].strip("\"'`,;()[]{}")
        if len(run) >= 16 and run not in now:
            found.add(run)
    for name in DEFINITION.findall(line):
        if not re.search(rf"\b{re.escape(name)}\b", now):
            found.add(name)
    return found


def affected(root: Path, base: str | None = None, head: str | None = None) -> list[str]:
    """Test files to run for the change from `base` (default: where this branch left main) to
    `head` (default: the working tree, untracked files included)."""
    repo = Repo(root)
    base = base or repo.base()
    if base is None:
        return []
    revs = [base, head] if head else [base]
    patterns: set[str] = set()
    for path, lines in _removed(repo, revs).items():
        if head:
            now = repo.old_text(head, path)
        else:
            file = root / path
            now = file.read_text(errors="ignore") if file.is_file() else ""
        for line in lines:
            patterns |= _gone(line, now)
    changed = set(repo.git("diff", "--name-only", "--no-renames", *revs).splitlines())
    if not head:
        changed |= set(repo.git("ls-files", "--others", "--exclude-standard").splitlines())
    tests = {path for path in changed if path.startswith(TEST_DIRS)}
    tests |= _mentioning(root, patterns, head)
    return sorted(path for path in tests if _is_test(path))


def _mentioning(root: Path, patterns: set[str], head: str | None) -> set[str]:
    """The test files holding any of `patterns`. A run of words is looked up by its second word
    among each file's own words (inside the run, a word stands between spaces in the file too),
    then checked whole; a lone name goes to git grep. git grep alone took minutes over the 40,000
    runs a move of 117 modules removed (2026-11-14)."""
    by_word: dict[str, list[str]] = {}
    names: list[str] = []
    for pattern in sorted(patterns):
        words = pattern.split()
        if len(words) > 2:
            by_word.setdefault(words[1], []).append(pattern)
        else:
            names.append(pattern)
    found: set[str] = set()
    if names:
        result = subprocess.run(
            ["git", "grep", "-l", "-F", "-f", "-", *([head] if head else []), "--", *TEST_DIRS],
            cwd=root,
            input="\n".join(names),
            capture_output=True,
            text=True,
            check=False,
        )
        found |= {line.removeprefix(f"{head}:") for line in result.stdout.splitlines()}
    if by_word:
        for path, text in _test_files(root, head):
            if any(
                run in text for word in by_word.keys() & set(text.split()) for run in by_word[word]
            ):
                found.add(path)
    return found


def _test_files(root: Path, head: str | None) -> list[tuple[str, str]]:
    """Each test file git knows and its text: in the working tree, or at `head`."""
    if head is None:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--", *TEST_DIRS], cwd=root, capture_output=True, text=True
        ).stdout.split("\0")
        return [
            (path, (root / path).read_text(errors="ignore"))
            for path in listed
            if _is_test(path) and (root / path).is_file()
        ]
    listed = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--name-only", head, "--", *TEST_DIRS],
        cwd=root,
        capture_output=True,
        text=True,
    ).stdout.split("\0")
    paths = [path for path in listed if _is_test(path)]
    batch = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=root,
        input="".join(f"{head}:{path}\n" for path in paths).encode(),
        capture_output=True,
    ).stdout
    files: list[tuple[str, str]] = []
    at = 0
    for path in paths:
        header_end = batch.index(b"\n", at)
        size = int(batch[at:header_end].split()[2])
        files.append((path, batch[header_end + 1 : header_end + 1 + size].decode(errors="ignore")))
        at = header_end + 1 + size + 1
    return files


def _is_test(path: str) -> bool:
    name = Path(path).name
    return name.startswith("test_") and name.endswith(".py") or ".test." in name


def main() -> int:
    tests = affected(ROOT)
    python = [path for path in tests if path.endswith(".py")]
    desktop = [path.removeprefix("desktop/") for path in tests if path.startswith("desktop/")]
    if python:
        print("scripts/test.sh " + " ".join(python) + " -q -n 4")
    if desktop:
        print("bun run --cwd desktop test " + " ".join(desktop))
    if not tests:
        print("affected_tests: no test mentions what this change removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
