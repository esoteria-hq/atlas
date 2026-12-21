"""Rules a change must keep, checked on what it adds rather than on the whole tree.

A change keeps limits (files up to 800 lines, Python functions up to 100, a guide's `AGENTS.md`,
each topic file in `docs/guides/`, and each `.claude/skills/verify-atlas/features/` map 10,000
words, a guide never a symlink) and new words say "user", not "rep".
Older files break both in places, so a change fails only when it makes a file, function or guide
cross its limit or grow further past it, adds a line that says "rep", adds words a user reads that
name the server's insides (`user_facing_words`), adds a lint suppression that doesn't name its rule
and say why (`suppressions`), adds a comment or desktop test title naming a Linear issue or a spec's
code, or a comment making an excuse or telling history with no record of why it stays
(`workaround_comments`), changes a prompt's words without recording them in its sources file
(`prompt_sources`), edits or deletes a migration the base holds, loosens an enforced boundary
without an ADR (`boundary_moves`), says a phrase `glossary_words.json` avoids (`glossary_words`),
points into the gitignored `.scratch/` (`scratch_links`), adds a desktop comment line past 100
characters (`comment_width`), or adds a test's own deadline loop beside `tests/waits.py`'s `until`
(`hand_rolled_waits`). It also fails a change that raises the total of
desktop/page-effects.json or leaves a line there for a file that is gone, so page code's effects
only go down. The base is where this branch left `origin/main` (CI's PR checkout, fetched two deep,
uses the merge commit's first parent); uncommitted and untracked files count as changes.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import cast

import boundary_moves
import comment_width
import glossary_words
import hand_rolled_waits
import prompt_sources
import scratch_links
import structural_rules
import suppressions
import user_facing_words
import workaround_comments

FILE_LIMIT = 800
FUNCTION_LIMIT = 100
SIZED = (".py", ".ts", ".tsx", ".mjs", ".js", ".ps1", ".sh")
GUIDE = "AGENTS.md"
# A guide is measured in words, so joining its wrapped lines makes no room: 800 lines at this
# repo's 13 words a line.
GUIDE_LIMIT = 10_000
MAKE_ROOM = (
    "move words out to where they belong: a rule a tool can check becomes that check and one line "
    "citing it; what a module does is its first line; a topic's detail is a file the guide names; "
    "only a rule that needs judgment stays. Delete a line only when a check or the code already "
    "says it"
)
# A guide's detail, a file per topic that the guide's map names (scripts/check_docs.py).
TOPIC_FILES = "docs/guides/"
SPLIT_TOPIC = "split it by topic into files of their own, each named in its guide's map"
FEATURE_MAP_DIR = ".claude/skills/verify-atlas/features/"
TRIM_FEATURE_MAP = (
    "trim historical run logs and keep only current entry points, commands, and assertions"
)
WORD_CAPPED_DIRS: tuple[tuple[str, str, str], ...] = (
    (TOPIC_FILES, "topic file", SPLIT_TOPIC),
    (FEATURE_MAP_DIR, "feature map", TRIM_FEATURE_MAP),
)
WORDED = (".py", ".ts", ".tsx", ".mjs", ".js", ".md", ".css", ".html", ".yaml", ".yml", ".sh")
SKIPPED = (
    ".scratch/",
    "desktop/src/contract/generated.ts",
    "tests/fixtures/",
    # Another project's code, copied in whole (THIRD_PARTY_NOTICES.md): its size is its own.
    "desktop/lint/you-might-not-need-an-effect.mjs",
)
# A migration on main has run on profiles already: a change to it would never reach them.
MIGRATIONS = "atlas/store/migrations/"
MERGED_MIGRATION = "a migration on main never changes, as profiles already ran it"
EDITED_MIGRATION = f"{MERGED_MIGRATION}: put the change in a new migration file"
GONE_MIGRATION = f"{MERGED_MIGRATION}: restore it, and put any change in a new migration"
PAGE_EFFECTS = "desktop/page-effects.json"
PAGE_EFFECTS_SHAPE = (
    'page-effects.json is not the shape lint reads: write it as JSON {"about": "<why>", '
    '"files": {"src/renderer/app/<file>": <its effects, a whole number above 0>}}'
)
DATA_MODELING = "desktop/data-modeling.json"
DATA_MODELING_KEYS = ("optionalBags", "shadowWireTypes")
DATA_MODELING_SHAPE = (
    'data-modeling.json is not the shape lint reads: write it as JSON {"about": "<why>", '
    '"optionalBags": {"src/<file>": <count>}, "shadowWireTypes": {"src/<file>": <count>}}'
)
ATLAS_DATA_MODELING = "atlas/data-modeling.json"
ATLAS_DATA_MODELING_CATEGORIES = (
    ("optionalBags", "optional-field bags"),
    ("stringlyDiscriminators", "stringly-typed discriminators"),
)
ATLAS_DATA_MODELING_KEYS = tuple(key for key, _ in ATLAS_DATA_MODELING_CATEGORIES)
ATLAS_DATA_MODELING_SHAPE = (
    "atlas/data-modeling.json is not the shape check_changes reads: write it as JSON "
    '{"about": "<why>", "optionalBags": {"atlas/<file>": <count>}, '
    '"stringlyDiscriminators": {"atlas/<file>": <count>}}'
)
# A stored value ("rep", 'rep', `rep`) or a wire method's name ("rep.rename") is kept as it is;
# the words around it are not.
STORED_VALUE = re.compile(r"""["'`]reps?(?:\.[\w.-]+)?["'`]""")  # allow-word: rep
# An ADR's file name is an identifier that never changes, whatever its words: the name of one on
# the base, in docs/adr/ itself, where the docs check reads them.
ADR_FILE = re.compile(r"docs/adr/[\w.-]*\w")
ADRS = "docs/adr/"
OLD_WORD = re.compile(r"\b(?:rep's|reps'|reps|rep)\b", re.IGNORECASE)  # allow-word: rep
ALLOW_WORD = "allow-word: rep"
# What a line saying the old word is told; main hints at ALLOW_WORD when a problem says it.
NEW_WORDS = 'new words say "user"'


class Repo:
    """The checkout being checked and the commit its changes are measured from."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def git(self, *args: str, check: bool = True) -> str:
        # A diff may carry bytes that aren't UTF-8 (a Latin-1 file); they read as U+FFFD.
        result = subprocess.run(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        if check and result.returncode != 0:
            raise SystemExit(f"check_changes: git {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout

    def base(self) -> str | None:
        if self.git("rev-parse", "--verify", "-q", "origin/main", check=False).strip():
            return self.git("merge-base", "origin/main", "HEAD").strip()
        return self.git("rev-parse", "--verify", "-q", "HEAD^1", check=False).strip() or None

    def added_lines(self, base: str) -> dict[str, list[tuple[int, str]]]:
        """Each changed file's added lines (number in the new file, text); untracked files whole.
        A moved file's lines are added only where the move changed them."""
        added: dict[str, list[tuple[int, str]]] = {}
        path = ""
        number = 0
        diff = self.git(
            "diff", "--unified=0", "--no-color", "--find-renames", "--no-ext-diff", base
        )
        for line in diff.splitlines():
            if line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else ""
            elif line.startswith("@@") and path:
                hunk = re.match(r"@@ -\S+ \+(\d+)", line)
                number = int(hunk.group(1)) if hunk else 0
            elif line.startswith("+") and path:
                added.setdefault(path, []).append((number, line[1:]))
                number += 1
        for untracked in self.git("ls-files", "--others", "--exclude-standard").splitlines():
            file = self.root / untracked
            if file.is_file():
                text = file.read_text(errors="ignore").splitlines()
                added[untracked] = list(enumerate(text, start=1))
        return added

    def old_text(self, base: str, path: str) -> str:
        return self.git("show", f"{base}:{path}", check=False)


def _skipped(path: str) -> bool:
    return path.startswith(SKIPPED)


def _functions(source: str) -> dict[str, tuple[int, int]]:
    """Every function's qualified name -> (first line, length in lines)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    found: dict[str, tuple[int, int]] = {}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    end = child.end_lineno or child.lineno
                    found[name] = (child.lineno, end - child.lineno + 1)
                walk(child, f"{name}.")

    walk(tree, "")
    return found


def _size_problems(repo: Repo, base: str, paths: list[str]) -> list[str]:
    problems: list[str] = []
    for path in paths:
        file = repo.root / path
        if path.rsplit("/", 1)[-1] == GUIDE and not _skipped(path):
            problems += _guide_problems(repo, base, path)
            continue
        capped = next(
            (
                (label, hint)
                for prefix, label, hint in WORD_CAPPED_DIRS
                if path.startswith(prefix) and path.endswith(".md")
            ),
            None,
        )
        if capped is not None:
            problems += _word_cap_problems(repo, base, path, *capped)
            continue
        if not path.endswith(SIZED) or _skipped(path) or not file.is_file():
            continue
        new = file.read_text(errors="ignore")
        old = repo.old_text(base, path)
        new_lines, old_lines = len(new.splitlines()), len(old.splitlines())
        if new_lines > FILE_LIMIT and new_lines > old_lines:
            problems.append(
                f"{path}:1: file is {new_lines} lines (limit {FILE_LIMIT}, was {old_lines}): "
                "split it by topic into a sibling module"
            )
        if not path.endswith(".py"):
            continue
        before = _functions(old)
        for name, (line, length) in _functions(new).items():
            was = before.get(name)
            if length > FUNCTION_LIMIT and (was is None or length > was[1]):
                grew = f", was {was[1]}" if was else ""
                problems.append(
                    f"{path}:{line}: {name} is {length} lines (limit {FUNCTION_LIMIT}{grew}): "
                    "split it into named steps"
                )
    return problems


def _guide_problems(repo: Repo, base: str, path: str) -> list[str]:
    file = repo.root / path
    if file.is_symlink():
        return [
            f"{path}:1: a guide is a real file, not a symlink: write its words in it, where the "
            "cap counts them"
        ]
    if not file.is_file():
        return []
    new = len(file.read_text(errors="ignore").split())
    old = len(repo.old_text(base, path).split())
    if new > GUIDE_LIMIT and new > old:
        return [f"{path}:1: guide is {new} words (limit {GUIDE_LIMIT}, was {old}): {MAKE_ROOM}"]
    return []


def _word_cap_problems(repo: Repo, base: str, path: str, label: str, hint: str) -> list[str]:
    file = repo.root / path
    if not file.is_file():
        return []
    new = len(file.read_text(errors="ignore").split())
    old = len(repo.old_text(base, path).split())
    if new > GUIDE_LIMIT and new > old:
        return [f"{path}:1: {label} is {new} words (limit {GUIDE_LIMIT}, was {old}): {hint}"]
    return []


def _is_exact_copy_skill(root: Path, path: str) -> bool:
    if not path.startswith("skills/"):
        return False
    source_path = (root / path).parent / "SOURCE.json"
    if not source_path.is_file():
        return False
    try:
        return bool(json.loads(source_path.read_text(encoding="utf-8")).get("exact_copy"))
    except (OSError, ValueError):
        return False


def _word_problems(
    root: Path, added: dict[str, list[tuple[int, str]]], adrs: frozenset[str]
) -> list[str]:
    problems: list[str] = []

    def unnamed(text: str) -> str:
        return ADR_FILE.sub(lambda name: "" if name.group(0) in adrs else name.group(0), text)

    for path, lines in added.items():
        if not path.endswith(WORDED) or _skipped(path) or _is_exact_copy_skill(root, path):
            continue
        for number, text in lines:
            if ALLOW_WORD in text:
                continue
            match = OLD_WORD.search(unnamed(STORED_VALUE.sub("", text)))
            if match:
                problems.append(f'{path}:{number}: says "{match.group(0)}": {NEW_WORDS}')
    return problems


def _baseline_squash(repo: Repo, base: str) -> str | None:
    """When a change introduces a new `*_baseline.sql` that replaces prior migrations, return its
    filename so `_migration_problems` allows deleting migrations strictly older than it."""
    mig_dir = repo.root / MIGRATIONS
    if not mig_dir.is_dir():
        return None
    added = [
        path.name
        for path in sorted(mig_dir.glob("*_baseline.sql"))
        if repo.git("ls-tree", "--name-only", base, f"{MIGRATIONS}{path.name}").strip()
        != f"{MIGRATIONS}{path.name}"
    ]
    return added[0] if len(added) == 1 else None


def _migration_problems(repo: Repo, base: str, changed: set[str]) -> list[str]:
    """Each migration the base holds that the change edits, deletes or renames. Rewording only
    its whole-line comments is no change: a profile records a migration by name and never reads
    it again. Deleting older migrations is allowed only when a new `*_baseline.sql` replaces
    them."""
    baseline = _baseline_squash(repo, base)
    return [
        f"{path}:1: {EDITED_MIGRATION if (repo.root / path).is_file() else GONE_MIGRATION}"
        for path in sorted(changed)
        if path.startswith(MIGRATIONS)
        and path.endswith(".sql")
        and repo.git("ls-tree", "--name-only", base, path).strip() == path
        and not (
            baseline is not None
            and not (repo.root / path).is_file()
            and path.removeprefix(MIGRATIONS) < baseline
        )
        and not (
            (repo.root / path).is_file()
            and _sql((repo.root / path).read_text()) == _sql(repo.old_text(base, path) or "")
        )
    ]


def _sql(text: str) -> list[str]:
    """A migration's lines but its whole-line comments."""
    return [line for line in text.splitlines() if not line.lstrip().startswith("--")]


def _page_effect_problems(repo: Repo, base: str) -> list[str]:
    """desktop/page-effects.json only goes down: lint holds each count to its file's effects, and
    this holds the total to the base's and each line to a file that is there."""
    file = repo.root / PAGE_EFFECTS
    if not file.is_file():
        return []
    now = _page_effect_counts(file.read_text())
    if now is None:
        return [f"{PAGE_EFFECTS}:1: {PAGE_EFFECTS_SHAPE}"]
    problems = [
        f'{PAGE_EFFECTS}:1: "{path}" is gone: delete its line, or move it to the file\'s new path'
        for path in sorted(now)
        if not (file.parent / path).is_file()
    ]
    old = _page_effect_counts(repo.old_text(base, PAGE_EFFECTS) or "")
    was = sum(old.values()) if old is not None else None
    total = sum(now.values())
    if was is not None and total > was:
        problems.append(
            f"{PAGE_EFFECTS}:1: page code's effects total {total}, was {was}: a page holds no "
            "new effect, so put it in a shared hook (lint names where) and keep the counts as they "
            "were"
        )
    return problems


def _page_effect_counts(text: str) -> dict[str, int] | None:
    """page-effects.json's counts by page file, or None when `text` isn't PAGE_EFFECTS_SHAPE."""
    try:
        read: object = json.loads(text)
    except json.JSONDecodeError:
        return None
    files = cast("dict[str, object]", read).get("files") if isinstance(read, dict) else None
    if not isinstance(files, dict):
        return None
    counts = cast("dict[str, object]", files)
    whole = {path: count for path, count in counts.items() if type(count) is int and count > 0}
    return whole if len(whole) == len(counts) else None


def _data_modeling_problems(repo: Repo, base: str) -> list[str]:
    """desktop/data-modeling.json only goes down: lint holds each file to its count, and this
    holds each category total to the base's and each line to a file that still exists."""
    file = repo.root / DATA_MODELING
    if not file.is_file():
        return []
    now = _data_modeling_counts(file.read_text(), DATA_MODELING_KEYS)
    if now is None:
        return [f"{DATA_MODELING}:1: {DATA_MODELING_SHAPE}"]
    old = _data_modeling_counts(repo.old_text(base, DATA_MODELING) or "", DATA_MODELING_KEYS)
    problems: list[str] = []
    for key, label in (
        ("optionalBags", "optional-field bags"),
        ("shadowWireTypes", "shadow wire types"),
    ):
        for path in sorted(now[key]):
            if not (file.parent / path).is_file():
                problems.append(f'{DATA_MODELING}:1: "{path}" is gone: delete its line from {key}')
        total = sum(now[key].values())
        was = sum(old[key].values()) if old is not None else None
        if was is not None and total > was:
            problems.append(
                f"{DATA_MODELING}:1: desktop {label} total {total}, was {was}: "
                "use discriminated unions and import wire types from src/contract/generated.ts"
            )
    return problems


def _atlas_data_modeling_problems(repo: Repo, base: str, changed: set[str]) -> list[str]:
    """atlas/data-modeling.json only goes down and stays exact on every changed Python file."""
    file = repo.root / ATLAS_DATA_MODELING
    if not file.is_file():
        return []
    now = _data_modeling_counts(file.read_text(), ATLAS_DATA_MODELING_KEYS)
    if now is None:
        return [f"{ATLAS_DATA_MODELING}:1: {ATLAS_DATA_MODELING_SHAPE}"]
    old = _data_modeling_counts(
        repo.old_text(base, ATLAS_DATA_MODELING) or "", ATLAS_DATA_MODELING_KEYS
    )
    problems: list[str] = []
    for key, label in ATLAS_DATA_MODELING_CATEGORIES:
        for path in sorted(now[key]):
            if not (repo.root / path).is_file():
                problems.append(
                    f'{ATLAS_DATA_MODELING}:1: "{path}" is gone: delete its line from {key}'
                )
        total = sum(now[key].values())
        was = sum(old[key].values()) if old is not None else None
        if was is not None and total > was:
            problems.append(
                f"{ATLAS_DATA_MODELING}:1: Python {label} total {total}, was {was}: "
                "atlas/data-modeling.json totals only go down; use discriminated unions and "
                "Literal/Enum types"
            )
    problems += _atlas_data_modeling_drift(repo, now, old, changed)
    return problems


def _atlas_data_modeling_drift(
    repo: Repo,
    now: dict[str, dict[str, int]],
    old: dict[str, dict[str, int]] | None,
    changed: set[str],
) -> list[str]:
    to_check = {
        path
        for path in changed
        if path.endswith(".py") and path.startswith(structural_rules.CHECKED_ROOTS)
    }
    if ATLAS_DATA_MODELING in changed:
        for key in ATLAS_DATA_MODELING_KEYS:
            old_section = old[key] if old is not None else {}
            for path in set(now[key]) | set(old_section):
                if now[key].get(path, 0) != old_section.get(path, 0):
                    to_check.add(path)
    problems: list[str] = []
    for path in sorted(to_check):
        target = repo.root / path
        if not target.is_file():
            continue
        if path.endswith(".py") and path.startswith(structural_rules.CHECKED_ROOTS):
            bags, stringly = structural_rules.model_findings(
                target.read_text(encoding="utf-8", errors="ignore")
            )
            actual = {"optionalBags": len(bags), "stringlyDiscriminators": len(stringly)}
        else:
            actual = {"optionalBags": 0, "stringlyDiscriminators": 0}
        for key, label in ATLAS_DATA_MODELING_CATEGORIES:
            listed = now[key].get(path, 0)
            found_count = actual[key]
            if found_count == listed:
                continue
            if found_count < listed:
                fix = (
                    f"delete its line from {key}"
                    if found_count == 0
                    else f"lower its count in {key} to {found_count}"
                )
                problems.append(
                    f'{ATLAS_DATA_MODELING}:1: "{path}" now has {found_count} {label}, '
                    f"listed as {listed}: {fix}"
                )
            else:
                problems.append(
                    f'{ATLAS_DATA_MODELING}:1: "{path}" has {found_count} {label}, '
                    f"listed as {listed} in {key}: fix the new finding instead of raising "
                    f"{ATLAS_DATA_MODELING}"
                )
    return problems


def _data_modeling_counts(text: str, keys: tuple[str, ...]) -> dict[str, dict[str, int]] | None:
    try:
        read: object = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(read, dict):
        return None
    parsed = cast("dict[str, object]", read)
    if not isinstance(parsed.get("about"), str):
        return None
    out: dict[str, dict[str, int]] = {}
    for key in keys:
        section = parsed.get(key)
        if not isinstance(section, dict):
            return None
        entries = cast("dict[str, object]", section)
        whole = {path: count for path, count in entries.items() if type(count) is int and count > 0}
        if len(whole) != len(entries):
            return None
        out[key] = whole
    return out


def _desktop_unused_export_problems(root: Path, base: str, changed: set[str]) -> list[str]:
    """Newly added exports in changed `desktop/src/` files that no other desktop file imports."""
    if not any(
        path.startswith("desktop/src/") and path.endswith((".ts", ".tsx")) for path in changed
    ):
        return []
    script = root / "desktop/scripts/check-unused.ts"
    if not script.is_file() or not (root / "desktop/node_modules/typescript").is_dir():
        return []
    bun = shutil.which("bun") or str(Path.home() / ".bun/bin/bun")
    if not Path(bun).is_file():
        return []
    result = subprocess.run(
        [bun, str(script), "--changed", base],
        cwd=root / "desktop",
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return []
    return [line for line in result.stdout.splitlines() if line.strip()]


def problems(root: Path, base: str | None = None) -> list[str] | None:
    """What the change in `root` since `base` (default: where it left origin/main) breaks, or
    None when there is no base to compare with."""
    repo = Repo(root)
    base = base or repo.base()
    if base is None:
        return None
    added = repo.added_lines(base)
    changed = set(repo.git("diff", "--name-only", "--no-renames", base).splitlines())
    code = {path: lines for path, lines in added.items() if not _skipped(path)}
    adrs = frozenset(
        name
        for name in repo.git("ls-tree", "--name-only", base, ADRS).splitlines()
        if name.endswith(".md")
    )
    return (
        _size_problems(repo, base, sorted(changed | set(added)))
        + _word_problems(root, added, adrs)
        + user_facing_words.problems(root, added)
        + glossary_words.problems(root, added)
        + scratch_links.problems(added)
        + comment_width.problems(added)
        + hand_rolled_waits.problems(root, added)
        + suppressions.problems(root, code)
        + workaround_comments.problems(root, code)
        + prompt_sources.problems(root, added, changed | set(added))
        + _migration_problems(repo, base, changed)
        + _page_effect_problems(repo, base)
        + _data_modeling_problems(repo, base)
        + _atlas_data_modeling_problems(repo, base, changed | set(added))
        + structural_rules.problems(
            root, lambda path: repo.old_text(base, path), changed | set(added)
        )
        + boundary_moves.problems(
            root, lambda path: repo.old_text(base, path), changed | set(added), added, adrs
        )
        + _desktop_unused_export_problems(root, base, changed | set(added))
    )


def main() -> int:
    found = problems(Path(__file__).resolve().parent.parent)
    if found is None:
        print("check_changes: no base to compare with (no origin/main, no parent); skipped")
        return 0
    for problem in found:
        print(problem)
    if found:
        print(f"check_changes: {len(found)} problem(s).")
    if any(NEW_WORDS in problem for problem in found):
        print(
            f"A line that must keep the word (a quotation, an old identifier) carries "
            f"`{ALLOW_WORD}`."
        )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
