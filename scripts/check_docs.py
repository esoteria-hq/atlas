"""Naming and reference rules that keep parallel worktrees from colliding.

ADRs and migrations are never numbered in sequence, and every reference to an ADR or spec
(docs/adr, docs/specs) points at a file that exists; a glob over them names no one file. The atomic
batch manifest is the only non-SQL file allowed in migrations. A guide's topic file
(`docs/guides/`) is named in some guide's map, and every reference to one outside `.scratch/`
points at a file that exists, so detail moved out of a guide stays reachable from it.
Each name a topic file puts in backticks is the code's.
Run with no arguments to check every file git knows about.
"""

import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ADR_DIR = "docs/adr/"
MIGRATIONS_DIR = "atlas/store/migrations/"
ADR_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
MIGRATION_NAME = re.compile(r"\d{12}_[a-z0-9]+(?:_[a-z0-9]+)*\.sql")
SPECS_DIR = "docs/specs/"
TOPICS_DIR = "docs/guides/"
# This repo's path, not another site's address that happens to hold one ("…/docs/guides/x.md").
# `workaround_comments` reads a comment's record with RECORD_REFERENCE too.
RECORD_REFERENCE = re.compile(
    r"(?<![\w./-])docs/(?:adr|specs)/[A-Za-z0-9_.-]*[A-Za-z0-9](?![\w.-]*\*)"
)
TOPIC_REFERENCE = re.compile(r"(?<![\w./-])docs/guides/[A-Za-z0-9_/.-]*\.md")
GUIDE = "AGENTS.md"
UNNAMED_TOPIC = (
    "no guide's map names this topic file: add a line for it to the map of the AGENTS.md whose "
    "area it covers"
)
MISSING_TOPIC = "point it at the topic's new file, or at its guide's map"
# Template examples and this checker's own tests name ADRs that deliberately don't exist.
UNCHECKED_REFERENCES = (
    ".claude/skills/domain-modeling/ADR-FORMAT.md",
    ".claude/skills/create-verification-skill/references/",
    "tests/scripts/",
)
# Notes record what was so when written, and a topic file split since then no longer exists.
UNCHECKED_TOPIC_REFERENCES = (".scratch/",)
UNKNOWN_NAME = (
    "is in no code: correct it from the code, or cut the sentence if it only restates the code"
)
# What a topic file's names are read against: every file but the docs, notes, the developer's
# skills, the bundled skills, prose and this checker's tests, which plant names that don't exist.
NOT_CODE = ("docs/", ".claude/", ".scratch/", "skills/", "tests/scripts/test_check_docs.py")
# Backticked words in topic files that name no code.
NOT_NAMES = frozenset(
    {
        # Secrets as a user might name them, which a coding job refuses or lets through.
        "GH_PAT",
        "DEPLOY_TOKEN",
        # Keys of the profile's config.yaml, which isn't in the repository.
        "voice.meeting_transcription",
        "voice.speech_model",
        "voice.keyterms",
        # Fields of the browser tools' results as the model reads them.
        "control.selected",
        "control.matches",
    }
)
SPAN = re.compile(r"`([^`\n]+(?:\n[^`\n]+)?)`")
NAME = re.compile(r"(?<![\w*$.>-])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?![\w*])")
PATH = re.compile(r"(?<![\w~/.<-])(?:[\w.-]+/)+[\w.-]*")
WORD = re.compile(r"[A-Za-z_$][\w$]*")
DOTTED = re.compile(r"(?<![\w$])[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+")
TYPE = re.compile(r"(?m)^\s*(?:export\s+)?(?:class|interface|type|enum|struct)\s+([A-Z]\w*)")
CREATE_TABLE = re.compile(
    r'(?is)CREATE\s+(?:VIRTUAL\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"?(\w+)"?\s*'
    r"(?:USING\s+\w+\s*)?\((.*?)\)\s*;"
)
ADD_COLUMN = re.compile(
    r"(?i)ALTER\s+TABLE\s+(\w+)\s+(?:ADD|RENAME)\s+COLUMN\s+(?:\w+\s+TO\s+)?(\w+)"
)
CODE_SUFFIXES = {"py", "ts", "tsx", "mjs", "js", "cjs", "swift", "sh", "sql", "cs", "ps1"}
FILE_SUFFIXES = CODE_SUFFIXES | {
    "md", "json", "jsonl", "yaml", "yml", "txt", "plist", "html", "css", "toml", "png", "svg",
    "pkl", "icns", "lock", "env", "nft",
}  # fmt: skip
WEB_SUFFIXES = {"com", "ai", "io", "org", "net"}


@dataclass(frozen=True)
class Code:
    """The names a topic file's backticked words are found among."""

    names: frozenset[str]
    # Each run of dotted names in the code, and each shorter run inside it.
    chains: frozenset[str]
    # A file's path without its suffix, and each tail of it: the names in each file it may be.
    modules: dict[str, list[frozenset[str]]]
    # A class, interface or type: the names in each file that defines one of that name.
    types: dict[str, list[frozenset[str]]]
    # A table its migrations make: its columns.
    columns: dict[str, set[str]]
    # Each file's and folder's path, and each run of folders in it.
    paths: frozenset[str]
    tops: frozenset[str]


def problems(root: Path, files: Iterable[Path]) -> list[str]:
    files = list(files)
    return (
        _file_problems(root, files)
        + _unnamed_topics(root, files)
        + _topic_problems(root, files, files)
    )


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
    topics = [path for path in files if path.relative_to(root).as_posix() in changed]
    return (
        _file_problems(root, read)
        + _unnamed_topics(root, files)
        + _topic_problems(root, files, topics)
    )


def _topic_candidates(topic_texts: Iterable[str]) -> tuple[frozenset[str], frozenset[str]]:
    """The identifier words and dotted chains that any topic file actually asks about."""
    words: set[str] = set()
    chains: set[str] = set()
    for text in topic_texts:
        for span in SPAN.finditer(text):
            chunk = span.group(1)
            if chunk.lstrip().startswith(("/", "~", "http")):
                continue
            for path in PATH.findall(chunk):
                chunk = chunk.replace(path, " ")
                cleaned = path.rstrip(".,;:)")
                _, dot, suffix = cleaned.rsplit("/", 1)[-1].rpartition(".")
                if dot and suffix:
                    words.add(suffix)
            for name in NAME.findall(chunk):
                if "." in name:
                    chains.add(name)
                    words.update(name.split("."))
                elif _code_looking(name):
                    words.add(name)
    return frozenset(words), frozenset(chains)


def _topic_problems(root: Path, files: list[Path], read: Iterable[Path]) -> list[str]:
    """Each name the code doesn't have in the topic files among `read`, the code being what
    `files` holds."""
    topics = sorted(
        path
        for path in read
        if path.relative_to(root).as_posix().startswith(TOPICS_DIR) and path.suffix == ".md"
    )
    if not topics:
        return []
    topic_texts = [(path, path.read_text(errors="ignore")) for path in topics]
    wanted_words, wanted_chains = _topic_candidates(text for _, text in topic_texts)
    code = _code(root, files, wanted_words=wanted_words, wanted_chains=wanted_chains)
    found: list[str] = []
    for path, text in topic_texts:
        rel = path.relative_to(root).as_posix()
        found += [
            f"{rel}:{number}: `{name}` {UNKNOWN_NAME}"
            for number, name, known in _names(text, code)
            if not known
        ]
    return found


_BINARY_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".icns",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".wav",
        ".mp3",
        ".mp4",
        ".m4a",
        ".ogg",
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".bin",
        ".onnx",
    }
)


def _code(
    root: Path,
    files: list[Path],
    *,
    wanted_words: frozenset[str] | None = None,
    wanted_chains: frozenset[str] | None = None,
) -> Code:
    names: set[str] = set()
    chains: set[str] = set()
    modules: defaultdict[str, list[frozenset[str]]] = defaultdict(list)
    types: defaultdict[str, list[frozenset[str]]] = defaultdict(list)
    columns: defaultdict[str, set[str]] = defaultdict(set)
    paths: set[str] = set()
    tops: set[str] = set()
    seen_dirs: set[str] = set()
    root_prefix = f"{root.as_posix().rstrip('/')}/"
    chain_heads = (
        frozenset(chain.partition(".")[0] for chain in wanted_chains)
        if wanted_chains is not None
        else None
    )
    for path in files:
        raw = path.as_posix()
        rel = (
            raw.removeprefix(root_prefix)
            if raw.startswith(root_prefix)
            else path.relative_to(root).as_posix()
        )
        segments = rel.split("/")
        if len(segments) > 1 and not rel.startswith("."):
            tops.add(segments[0])
        # Index every suffix of the file path, and each parent directory slice once.
        n_seg = len(segments)
        for start in range(n_seg):
            paths.add("/".join(segments[start:]))
        if n_seg > 1:
            parent = "/".join(segments[:-1])
            if parent not in seen_dirs:
                seen_dirs.add(parent)
                for start in range(n_seg - 1):
                    for end in range(start + 1, n_seg):
                        paths.add("/".join(segments[start:end]))
        suffix = path.suffix
        if rel.startswith(NOT_CODE) or suffix == ".md" or suffix.lower() in _BINARY_SUFFIXES:
            continue
        try:
            text = path.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        all_words = WORD.findall(text)
        found = (
            wanted_words.intersection(all_words)
            if wanted_words is not None
            else frozenset(all_words)
        )
        if "." in text and (wanted_chains is None or (chain_heads and chain_heads & found)):
            for run in set(DOTTED.findall(text)):
                parts = run.split(".")
                n_parts = len(parts)
                if n_parts == 2:
                    if wanted_chains is None or run in wanted_chains:
                        chains.add(run)
                else:
                    for start in range(n_parts - 1):
                        for end in range(start + 2, n_parts + 1):
                            sub = ".".join(parts[start:end])
                            if wanted_chains is None or sub in wanted_chains:
                                chains.add(sub)
        if found:
            names |= found
            module = rel.rsplit(".", 1)[0] if "." in segments[-1] else rel
            tails = module.split("/")
            for start in range(len(tails)):
                modules["/".join(tails[start:])].append(found)
            for defined in set(TYPE.findall(text)):
                if wanted_words is None or defined in wanted_words:
                    types[defined].append(found)
        if suffix == ".sql":
            uncommented = re.sub(r"--[^\n]*", "", text)
            for table, body in CREATE_TABLE.findall(uncommented):
                columns[table] |= set(WORD.findall(body))
            for table, column in ADD_COLUMN.findall(uncommented):
                columns[table].add(column)
    return Code(
        frozenset(names),
        frozenset(chains),
        dict(modules),
        dict(types),
        dict(columns),
        frozenset(paths),
        frozenset(tops),
    )


def _names(text: str, code: Code) -> Iterator[tuple[int, str, bool]]:
    """Each code-looking name in `text`'s backticks: its line, itself and whether the code has
    it. A path names a file of the repository by its code suffix or its top folder; one of the
    profile's, a folder or a web address isn't checked."""
    for span in SPAN.finditer(text):
        words = span.group(1)
        number = text.count("\n", 0, span.start()) + 1
        if words.lstrip().startswith(("/", "~", "http")):
            continue
        for path in PATH.findall(words):
            words = words.replace(path, " ")
            if "<" not in path and "." not in path.split("/")[0].strip("."):
                yield number, path, _known_path(path.rstrip(".,;:)"), code)
        for name in NAME.findall(words):
            if "." in name or _code_looking(name):
                yield number, name, _known_name(name, code)


def _code_looking(word: str) -> bool:
    core = word.strip("_")
    return not word.endswith("_") and (
        ("_" in core and any(c.isalpha() for c in core))
        or re.search(r"[a-z][A-Z]", word) is not None
    )


def _known_path(path: str, code: Code) -> bool:
    stem, dot, suffix = path.rsplit("/", 1)[-1].rpartition(".")
    if not dot or not stem or path in code.paths:
        return True
    if suffix in CODE_SUFFIXES or (suffix in FILE_SUFFIXES and path.split("/")[0] in code.tops):
        return False
    module = path.rsplit(".", 1)[0]
    return (
        suffix in FILE_SUFFIXES
        or module not in code.modules
        or any(suffix in names for names in code.modules[module])
    )


def _known_name(name: str, code: Code) -> bool:
    parts = name.split(".")
    if name in NOT_NAMES or name in code.chains or parts[-1] in WEB_SUFFIXES:
        return True
    if len(parts) == 1:
        return name in code.names
    if parts[-1] in FILE_SUFFIXES:
        return name in code.paths
    if len(parts) == 2 and parts[1] in code.columns.get(parts[0], ()):
        return True
    if parts[0] in code.types:
        return any(parts[1] in names for names in code.types[parts[0]])
    for end in range(len(parts), 0, -1):
        module = "/".join(parts[:end])
        if module in code.modules:
            return end == len(parts) or any(parts[end] in names for names in code.modules[module])
    return all(part in code.names for part in parts if _code_looking(part) or part[:1].isupper())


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
    if path.suffix.lower() in _BINARY_SUFFIXES:
        return []
    text = path.read_text(errors="ignore")
    if "docs/" not in text:
        return []
    found = [
        f"{rel}:{text.count('\n', 0, match.start()) + 1}: {name} does not exist"
        for match in RECORD_REFERENCE.finditer(text)
        if not (root / (name := match.group(0))).is_file()
    ]
    if not rel.startswith(UNCHECKED_TOPIC_REFERENCES) and "docs/guides/" in text:
        for match in TOPIC_REFERENCE.finditer(text):
            name = match.group(0)
            if not (root / name).is_file():
                line = text.count("\n", 0, match.start()) + 1
                found.append(f"{rel}:{line}: {name} does not exist: {MISSING_TOPIC}")
    return found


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
