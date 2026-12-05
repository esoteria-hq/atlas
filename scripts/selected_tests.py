"""The engine test files a pull request's change can reach, which ci.yml's engine test shards run
on a pull request. The merge queue runs every file, so a change this misses
still meets the whole suite before it reaches main
(docs/adr/2026-11-21-a-pull-requests-engine-tests-are-chosen-by-what-its-change-reaches.md).

A changed file selects the test files that can reach it:

- A Python module (under atlas/, tests/, evals/, scripts/, infra/ or formal/, importable by name
  from pytest's `pythonpath`): every test file that imports it, directly or through other modules,
  at the top of a file or inside a function. Importing a module runs its packages' __init__ files;
  a test file also imports every conftest.py in its folder and the folders above it; a module
  named in a string (a patch target, a plugin, `import_module("atlas.x")`, an f-string's leading
  `"atlas.x."`) counts as imported where the string is written; `pkgutil.iter_modules(p.__path__)`
  imports every module of `p`. A dynamic import none of these follow is in KNOWN_DYNAMIC with how
  its target is reached, and tests/scripts/test_selected_tests.py fails on one that isn't.
- Any other file of the tooling folders (TOOLING: verify-atlas, evals, scripts, formal), or an
  input only code outside the engine reads as text (READ_AS_TEXT): the code outside the engine
  that spells its top folder's name in a string, lives in that tooling folder, or walks a folder
  holding it, and the test files that reach that code. The engine never reads these: it reaches
  outside atlas/ only through atlas/paths.py, which names none of them (the same tests hold both).
  A walk's folder is where a path climbed from the file's own place or an imported module's
  lands, a root bound at the top of any module the file imports, or the working folder; a test
  lists each file that lists files and names a root yet walks none of the repo but its own.
- A module is also read as text by that same code, so it selects that code's tests too. Code
  that only lists files by name (LISTS_NAMES_ONLY: the dealing of test files into shards and
  processes, which every test imports) reads none.

An input that changes no test (NAMED_ONLY: the shard times) selects the tests of the code that
names it. Everything else reruns every test file: an input on RERUN_EVERYTHING, and any path this
script can't place. A change to docs or to the desktop's own files selects none
(scripts/ci_changes.py).

    python3 scripts/selected_tests.py               this branch's selection against origin/main
    python3 scripts/selected_tests.py --replay=60   what each of the last 60 merged PRs would
                                                    have run, by today's import graph (needs gh)

ci.yml's `changes` job plans the shards through scripts/ci_changes.py. Standard library only, so
that job needs no install.
"""

from __future__ import annotations

import ast
import json
import math
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import ci_changes
from shard_parts import cores

# The folders whose Python the graph reads, and the folders pytest's `pythonpath` imports from
# (pyproject.toml): a module's name is its path below one of them.
SCANNED = ("atlas", "tests", "evals", "scripts", "infra", "formal")
IMPORT_ROOTS = ("", "scripts", "infra/server")
SKIPPED = {"__pycache__", "node_modules", ".venv", ".git"}
ENGINE = "atlas/"
TOOLING = (".claude/skills/verify-atlas/", "evals/", "scripts/", "formal/")
SHARDS = 8
DURATIONS = Path("tests/durations.json")

# Inputs that rerun every test file, and why. An exact path is checked before anything else; a
# folder (ending in /) only once its file is neither a module, a tooling file nor on READ_AS_TEXT.
RERUN_EVERYTHING: tuple[tuple[str, str], ...] = (
    ("pyproject.toml", "pytest's options and path, and the dependencies every test runs on"),
    ("uv.lock", "the dependencies every test runs on"),
    (".python-version", "the Python every test runs on"),
    ("tests/conftest.py", "the fixtures and options every test runs with"),
    ("tests/waits.py", "how long every test's waits last"),
    ("scripts/selected_tests.py", "this selection"),
    ("scripts/ci_changes.py", "which test jobs run"),
    ("scripts/check", "how the tests run"),
    ("scripts/test.sh", "how the tests run"),
    ("scripts/shard_parts.py", "how a shard's tests are dealt into processes"),
    (".github/workflows/ci.yml", "the workflow that runs every engine test, and how"),
    (
        ".github/",
        "the actions the engine test job runs (desktop-packages installs what the Canvas "
        "compiler's tests need)",
    ),
    (
        "atlas/",
        "the engine's data (prompts, migrations, catalogues), read by modules every test loads",
    ),
    ("skills/", "the bundled skills the engine loads"),
    ("config/", "the engine's shipped settings"),
    ("cloud_computer/wire.json", "the cloud computer's wire, which the engine reads at import"),
    ("infra/", "the server's and machines' files beside the server's modules"),
    ("desktop/", "a desktop file the engine's tests read (scripts/ci_changes.py READ_BY_ENGINE)"),
    ("tests/", "test data, read by helpers every test loads"),
)
CANT_PLACE = "a path the selection can't place"
# Inputs that change no test, which select only the tests of the code that names them. That code
# is looked for outside DEALS_ONLY, which every test imports and which only deals the test files
# by the shard times.
NAMED_ONLY: dict[str, str] = {
    "tests/durations.json": "how the test files are dealt into shards, which changes no test",
}
DEALS_ONLY = "tests/conftest.py"
# Inputs outside the tooling folders that only code outside the engine reads, as text, and no
# program an engine test starts reads: each selects the tests of the code that reads it, as a
# tooling file does (Graph.readers). The engine names none of them in atlas/paths.py, its one way
# out of atlas/ (tests/scripts/test_selected_tests.py holds that).
READ_AS_TEXT: dict[str, str] = {
    "desktop/src/renderer/app/": (
        "the app map's test walks it, the routine suggestions test reads New routine's templates"
    ),
    ".github/workflows/": "the workflows' tests; not ci.yml",
    ".github/ci-budgets.json": "the CI budgets' tests, through scripts/ci_budgets.py",
    "THIRD_PARTY_NOTICES.md": "the imported skills' checks, that it names each one's licence",
    "cloud_computer/": "the tests that read its files (no engine test loads its code); not wire",
}

# Dynamic imports the graph can't follow on its own, and how each one's target is still reached.
BY_STRING = "the dotted path is a string where it is written, which counts as an import there"
BY_FOLDER = "it loads a file of a tooling folder, which the test spells (TOOLING)"
BY_INFRA = "it loads a file under infra/ beside the server's modules, which reruns everything"
BY_DESKTOP = "it loads a desktop file ci_changes.READ_BY_ENGINE lists, which reruns everything"
BY_LISTING = "it imports each module of a package it lists, and listing one imports them all"
KNOWN_DYNAMIC: dict[tuple[str, str], str] = {
    ("atlas/tools/__init__.py", "__import__"): BY_LISTING,
    ("atlas/cli.py", "import_module"): BY_STRING,
    ("scripts/gen_contracts.py", "import_module"): BY_LISTING,
    ("tests/api/test_contracts_forbid_extra.py", "import_module"): BY_LISTING,
    ("tests/test_native_connectors.py", "import_module"): BY_STRING,
    ("tests/test_conformance_says_why_it_was_refused.py", "spec_from_file_location"): BY_INFRA,
    ("tests/test_published_results.py", "spec_from_file_location"): BY_INFRA,
    ("tests/test_helper_conformance_survives_a_slow_helper.py", "spec_from_file_location"): (
        BY_DESKTOP
    ),
    ("tests/api/loop_passes.py", "__import__"): BY_STRING,
    ("tests/store/test_lifecycles.py", "import_module"): BY_STRING,
    ("tests/harness/test_model_error_words.py", "import_module"): BY_LISTING,
    ("tests/api/test_verify_atlas_chats.py", "run_path"): BY_FOLDER,
    ("tests/api/test_verify_atlas_chats.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/api/test_verify_atlas_computer.py", "import_module"): BY_FOLDER,
    ("tests/api/test_verify_atlas_seeded_purchase.py", "run_path"): BY_FOLDER,
    ("tests/api/test_verify_atlas_seeded_purchase.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/api/test_verify_atlas_stackless.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/api/test_verify_live_drive.py", "import_module"): BY_FOLDER,
    ("tests/api/test_verify_lost_slack.py", "run_path"): BY_FOLDER,
    ("tests/api/test_verify_send_across_restart.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_chat_next_steps.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_chat_titles.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_compose_reads_connection.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_compression_summaries.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_user_stories.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_rolodex_score.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_task_routing.py", "spec_from_file_location"): BY_FOLDER,
    ("tests/evals/test_tools_and_memory.py", "run_path"): BY_FOLDER,
    ("tests/scripts/test_verify_live_productivity.py", "import_module"): BY_FOLDER,
    ("tests/scripts/test_verify_productivity.py", "import_module"): BY_FOLDER,
    ("tests/scripts/test_cloud_computer_extensions.py", "spec_from_file_location"): BY_INFRA,
    ("tests/scripts/test_verify_desktop_package.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/chat-next-steps/run.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/chat-titles/run.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/compression-summaries/run.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/user-stories/run.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/rolodex-score/compare.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/rolodex-score/run.py", "spec_from_file_location"): BY_FOLDER,
    ("evals/task-routing/run.py", "spec_from_file_location"): BY_FOLDER,
}
# Files that list a folder's files by name only, never reading one, so a listing reads nothing.
LISTS_NAMES_ONLY: dict[str, str] = {
    "tests/conftest.py": "it lists the test files to deal them into shards by their times",
    "scripts/shard_parts.py": "it lists the test files to deal them into processes by their times",
}
IMPORTS = {"import_module", "__import__"}
LISTS = {"iter_modules", "walk_packages"}
BY_PATH = {"spec_from_file_location", "run_path"}
DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?::\w+)?")
SEPARATOR = re.compile(r"[/\\]+")
GIT_LISTS = re.compile(r"ls-files|ls-tree|[\"']grep[\"']")
WALKS = re.compile(
    r"rglob\(|os\.walk\(|\.glob\(|iterdir\(|scandir\(|listdir\(|" + GIT_LISTS.pattern
)
# A path built from a module's place, the file's own (`__file__`) or another's (`atlas.__file__`):
# how far up it climbs, by `.parent`, `.parents[n]` or `dirname`, then the folders it spells below.
PLACE = r"(?<![\w.])(?P<of>(?:[A-Za-z_]\w*\.)*)__file__"
FROM_HERE = re.compile(
    PLACE + r"\s*\)+(?:\s*\.\s*(?:resolve|absolute)\(\))?"
    r"(?P<up>(?:\s*\.\s*parent(?!s))+|\s*\.\s*parents\[(?P<n>\d+)\])"
    r"(?P<down>(?:\s*/\s*[\"'][^\"']+[\"']|\s*\.\s*joinpath\(\s*[\"'][^\"']+[\"']\s*\))*)"
)
DIRNAMES = re.compile(
    r"(?P<up>(?:[\w.]*\bdirname\(\s*)+)(?:[\w.]*\b(?:abspath|realpath)\(\s*)?" + PLACE
)
# The working folder, the repo's root wherever the tests and scripts run: asked for, named as
# `.` or `os.curdir` (an empty Path is it too), git's top level, or pytest's root.
WORKING_FOLDER = re.compile(
    r"cwd\(\)|\bPath\(\s*(?:[\"']\.?/?[\"'])?\s*\)|(?:abspath|realpath)\(\s*[\"']\.[\"']"
    r"|(?:walk|listdir|scandir)\(\s*[\"']\.[\"']|\bcurdir\b|--show-toplevel"
    r"|\broot(?:path|dir)\b|\binvocation_(?:params|dir)\b"
)
# The calls that start a command, which runs in the working folder unless given `cwd=`.
STARTS = {"run", "Popen", "check_output", "check_call", "call", "create_subprocess_exec"}


@dataclass
class Facts:
    """What one Python file's source says about what it imports and reads."""

    names: set[str] = field(default_factory=set[str])  # module names it imports, absolute
    prefixes: set[str] = field(default_factory=set[str])  # it imports every module below these
    listed: set[tuple[str, bool]] = field(
        default_factory=set[tuple[str, bool]]
    )  # (package, every descendant)
    nearby: set[tuple[str, str]] = field(
        default_factory=set[tuple[str, str]]
    )  # (name, call): a constant dynamic
    # import, which may name a file beside it or one only a path loads
    dynamic: set[str] = field(default_factory=set[str])  # dynamic import calls it can't follow
    segments: set[str] = field(default_factory=set[str])  # path segments its strings spell
    walks: set[str] = field(default_factory=set[str])  # folders below which it lists files
    from_modules: set[tuple[str, int, tuple[str, ...]]] = field(
        default_factory=set[tuple[str, int, tuple[str, ...]]]
    )  # (module, up, down): a path it builds from a module's place, which Graph.build lands
    lists_files: bool = False  # it calls something that lists files
    climbs: dict[str, str] = field(default_factory=dict[str, str])  # module-level names bound
    # to a folder it climbs to from its own place (or the working folder, ""), which an importer
    # that lists files walks


def _call_name(node: ast.Call) -> str:
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _absolute(node: ast.ImportFrom, package: str) -> str:
    if not node.level:
        return node.module or ""
    parts = package.split(".") if package else []
    parts = parts[: len(parts) - (node.level - 1)]
    return ".".join([*parts, *([node.module] if node.module else [])])


def _call(node: ast.Call, facts: Facts, bound: dict[str, str], package: str) -> None:
    name = _call_name(node)
    first = node.args[0] if node.args else None
    if name in IMPORTS:
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            facts.names.add(first.value)
            facts.nearby.add((first.value, name))
        elif isinstance(first, ast.JoinedStr) and isinstance(first.values[0], ast.Constant):
            facts.prefixes.add(str(first.values[0].value).rstrip("."))
        else:
            facts.dynamic.add(name)
    elif name in LISTS:
        every = name == "walk_packages"
        if isinstance(first, ast.Name) and first.id == "__path__":
            facts.listed.add((package, every))
        elif isinstance(first, ast.Attribute) and first.attr == "__path__":
            base = first.value
            if isinstance(base, ast.Name) and base.id in bound:
                facts.listed.add((bound[base.id], every))
            else:
                facts.dynamic.add(name)
        else:
            facts.dynamic.add(name)
    elif name in BY_PATH:
        facts.dynamic.add(name)


Climb = tuple[str, int, list[str]]


def _climbs_in(text: str) -> list[Climb]:
    """Each path `text` builds from a module's place: the module ("" for its own file, else the
    name it is reached by), how many folders up it lands (one is the file's own folder), and the
    folders it spells below."""
    if "__file__" not in text:
        return []
    climbs: list[Climb] = []
    for climb in FROM_HERE.finditer(text):
        up = int(climb["n"]) + 1 if climb["n"] else climb["up"].count("parent")
        down = re.findall(r"[\"']([^\"']+)[\"']", climb["down"])
        climbs.append((climb["of"].rstrip("."), up, down))
    for climb in DIRNAMES.finditer(text):
        climbs.append((climb["of"].rstrip("."), climb["up"].count("dirname("), []))
    return climbs


def _landed(path: str, up: int, down: Iterable[str]) -> str:
    """Where a climb `up` folders from the file at `path`, then down `down`, lands ("" for the
    repo's root, and for anything above it)."""
    here = path.split("/")[:-1]
    landed = posixpath.normpath("/".join([*here[: max(0, len(here) - (up - 1))], *down]))
    return "" if landed == "." or landed.startswith("..") else landed


def walked(path: str, text: str, git_elsewhere: bool = False) -> set[str]:
    """The folders below which the file at `path` lists files ("" for the whole repo): where each
    path it builds from its own place lands, or the root when it lists from the working folder or
    lists with git there. `git_elsewhere`: every command it starts is given a folder of its own
    (a scratch repo), so its git lists that. A root it imports, and a path it builds from another
    module's place, are added by Graph.build."""
    if not WALKS.search(text):
        return set()
    folders = {_landed(path, up, down) for of, up, down in _climbs_in(text) if not of}
    if WORKING_FOLDER.search(text) or (GIT_LISTS.search(text) and not git_elsewhere):
        folders.add("")
    return folders


def _git_elsewhere(calls: list[ast.Call]) -> bool:
    started = [call for call in calls if _call_name(call) in STARTS]
    return bool(started) and all(
        any(word.arg == "cwd" for word in call.keywords) for call in started
    )


def _climbs(path: str, text: str, tree: ast.Module) -> dict[str, str]:
    """The module-level names the file at `path` binds to a folder it climbs to from its own place,
    to the working folder, or to a folder an earlier such name holds."""
    climbs: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value:
            targets, value = [node.target], node.value
        else:
            continue
        source = ast.get_source_segment(text, value) or ""
        held = [
            climbs[name.id]
            for name in ast.walk(value)
            if isinstance(name, ast.Name) and name.id in climbs
        ]
        own = [_landed(path, up, down) for of, up, down in _climbs_in(source) if not of]
        if own:
            folder = own[0]
        elif WORKING_FOLDER.search(source):
            folder = ""
        elif held:
            folder = held[0]
        else:
            continue
        climbs |= {target.id: folder for target in targets if isinstance(target, ast.Name)}
    return climbs


def _segments(text: str) -> set[str]:
    """The path segments a string spells: the whole string's, or in one holding several words (a
    command, a sentence), those of each word that is a path."""
    words = text.split()
    if len(words) > 1:
        words = [word for word in words if "/" in word or "\\" in word]
    return {segment for word in words for segment in SEPARATOR.split(word.strip("`'\"(),:;"))}


def facts_of(text: str, package: str, path: str = "") -> Facts:
    """The imports, named modules, spelled path segments and walks in one file's source;
    `package` is the package a relative import starts from."""
    tree = ast.parse(text)
    facts = Facts(lists_files=bool(WALKS.search(text)), climbs=_climbs(path, text, tree))
    # A string standing alone as a statement (a docstring) is never read as a path or a name.
    docstrings: set[int] = set()
    bound: dict[str, str] = {}
    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr):
            docstrings.add(id(node.value))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                facts.names.add(alias.name)
                local = alias.asname or alias.name.split(".")[0]
                bound[local] = alias.name if alias.asname else local
        elif isinstance(node, ast.ImportFrom):
            base = _absolute(node, package)
            facts.names.add(base)
            for alias in node.names:
                facts.names.add(f"{base}.{alias.name}")
                bound[alias.asname or alias.name] = f"{base}.{alias.name}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            if DOTTED.fullmatch(node.value):
                facts.names.add(node.value.split(":")[0])
            facts.segments |= _segments(node.value)
        elif isinstance(node, ast.Call):
            calls.append(node)
    for call in calls:
        _call(call, facts, bound, package)
    facts.walks = walked(path, text, _git_elsewhere(calls))
    for of, up, down in _climbs_in(text):
        first, _, rest = of.partition(".")
        if first in bound:
            module = ".".join(part for part in (bound[first], rest) if part)
            facts.from_modules.add((module, up, tuple(down)))
    return facts


def module_names(path: str) -> list[str]:
    """The names pytest's path imports `path` by: one per import root it sits below."""
    names: list[str] = []
    if not path.endswith(".py") or not path.startswith(tuple(f"{top}/" for top in SCANNED)):
        return names
    for root in IMPORT_ROOTS:
        if root and not path.startswith(f"{root}/"):
            continue
        parts = path[len(root) + 1 if root else 0 : -3].split("/")
        if parts[-1] == "__init__":
            parts.pop()
        if parts and all(part.isidentifier() for part in parts):
            names.append(".".join(parts))
    return names


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") and name.startswith("test_") and name.endswith(".py")


def _files(root: Path, tops: Iterable[str]) -> list[str]:
    found: list[str] = []
    for top in tops:
        for folder, folders, names in os.walk(root / top):
            folders[:] = sorted(name for name in folders if name not in SKIPPED)
            here = Path(folder).relative_to(root).as_posix()
            found += [f"{here}/{name}" for name in sorted(names) if name.endswith(".py")]
    return found


@dataclass
class Graph:
    """Who imports and who reads each Python file under SCANNED. Nodes are paths; a module name
    nothing defines (a deleted module still imported) is a node `module:<name>`."""

    importers: dict[str, set[str]]
    facts: dict[str, Facts]
    modules: dict[str, str]
    loose: set[str]  # stems of Python files outside SCANNED, which only a path or sys.path loads

    @classmethod
    def build(cls, root: Path) -> Graph:
        files = _files(root, SCANNED)
        modules: dict[str, str] = {}
        for path in files:
            for name in module_names(path):
                modules.setdefault(name, path)
        loose = {Path(path).stem for path in _files(root, _other_tops(root))}
        graph = cls({}, dict(zip(files, _read_all(root, files), strict=True)), modules, loose)
        tops = {name.split(".")[0] for name in modules}
        for path, facts in graph.facts.items():
            if facts.lists_files and not path.startswith(ENGINE):  # the engine reads none
                facts.walks |= graph._climbs_imported(facts) | graph._from_modules(facts)
            for target in graph._targets(path, facts, tops):
                graph.importers.setdefault(target, set()).add(path)
            if is_test(path):
                for conftest in _conftests(root, path):
                    graph.importers.setdefault(conftest, set()).add(path)
        return graph

    def _targets(self, path: str, facts: Facts, tops: set[str]) -> set[str]:
        """The files `path` imports, and the names of modules it imports that nothing defines."""
        targets: set[str] = set()
        for name in facts.names:
            if name.split(".")[0] in tops:
                targets |= self._resolve(name)
        for prefix in facts.prefixes:
            targets |= {f for n, f in self.modules.items() if n.startswith(f"{prefix}.")}
        for package, every in facts.listed:
            depth = package.count(".") + 1
            targets |= {
                f
                for n, f in self.modules.items()
                if n.startswith(f"{package}.") and (every or n.count(".") == depth)
            }
        for name, call in facts.nearby:
            # A script that puts its own folder on sys.path imports a sibling by its bare name.
            beside = f"{path.rpartition('/')[0]}/{name.replace('.', '/')}.py"
            if beside in self.facts:
                targets.add(beside)
            elif name.split(".")[0] not in tops and name in self.loose:
                facts.dynamic.add(call)
        targets.discard(path)
        return targets

    def _climbs_imported(self, facts: Facts) -> set[str]:
        """The folders every module a file imports climbed to, however the file uses the names
        that hold them (`from release import ROOT`, `release.ROOT`)."""
        found: set[str] = set()
        for name in facts.names:
            for module in (name, name.rpartition(".")[0]):
                if source := self.modules.get(module):
                    found |= set(self.facts[source].climbs.values())
        return found

    def _from_modules(self, facts: Facts) -> set[str]:
        """Where the paths a file builds from another module's place land (`atlas.__file__`). A
        module outside the repo (the standard library's) lands nowhere in it."""
        return {
            _landed(self.modules[module], up, down)
            for module, up, down in facts.from_modules
            if module in self.modules
        }

    def _resolve(self, name: str) -> set[str]:
        """The files importing `name` runs: the module and its packages' __init__ files."""
        parts = name.split(".")
        # A name no file defines may be a module since deleted, or a name inside one.
        missing: set[str] = set() if name in self.modules else {f"module:{name}"}
        for end in range(len(parts), 0, -1):
            found = self.modules.get(".".join(parts[:end]))
            if found:
                parents = (self.modules.get(".".join(parts[:i])) for i in range(1, end))
                return missing | {found, *(parent for parent in parents if parent)}
        return missing

    def reached_from(self, starts: Iterable[str], skip: frozenset[str] = frozenset()) -> set[str]:
        """`starts` and every file that imports one, directly or not, passing through none of
        `skip`."""
        seen = set(starts)
        stack = list(seen)
        while stack:
            for importer in self.importers.get(stack.pop(), ()):
                if importer not in seen and importer not in skip:
                    seen.add(importer)
                    stack.append(importer)
        return seen

    def readers(self, path: str) -> set[str]:
        """The code outside the engine that can read `path` as a file: it walks a folder holding
        `path`, lives in the tooling folder holding `path`, or spells the path. A module's
        path is spelled by its file name (code reading one module's source names that file, or
        names the module, which counts as importing it); any other file's by its top folder,
        since its readers may list the folders below that. A file on LISTS_NAMES_ONLY reads
        none: what it does read it names, and NAMED_ONLY or RERUN_EVERYTHING lists that."""
        top, name = path.split("/")[0], path.rsplit("/", 1)[-1]
        spelled = name if module_names(path) else top
        area = next((folder for folder in TOOLING if path.startswith(folder)), None)
        return {
            file
            for file, facts in self.facts.items()
            if not file.startswith(ENGINE)
            and file not in LISTS_NAMES_ONLY
            and (
                spelled in facts.segments
                or any(path.startswith(f"{folder}/") or not folder for folder in facts.walks)
                or bool(area and file.startswith(area))
            )
        }


def _other_tops(root: Path) -> list[str]:
    return [
        entry.name
        for entry in sorted(root.iterdir())
        if entry.is_dir() and entry.name not in SKIPPED and entry.name not in SCANNED
    ]


def _conftests(root: Path, test: str) -> list[str]:
    parts = test.split("/")[:-1]
    found = ["/".join([*parts[:end], "conftest.py"]) for end in range(len(parts), 0, -1)]
    return [path for path in found if (root / path).is_file()]


def _read(root: Path, path: str) -> Facts:
    names = module_names(path)
    if not names:
        package = ""
    elif path.endswith("/__init__.py"):
        package = names[0]
    else:
        package = names[0].rpartition(".")[0]
    try:
        facts = facts_of((root / path).read_text(errors="ignore"), package, path)
    except SyntaxError:
        return Facts(dynamic={"unparsable"})
    if path in LISTS_NAMES_ONLY:
        facts.walks.clear()
        facts.lists_files = False
    return facts


def _read_all(root: Path, files: list[str]) -> list[Facts]:
    """Each file's facts. Parsing is most of the selection's time, so a tree the size of the
    repo's is read on every core this process may use; a small one isn't worth starting the
    processes."""
    if len(files) < 500:
        return [_read(root, path) for path in files]
    with ProcessPoolExecutor(cores()) as pool:
        return list(pool.map(_read, [root] * len(files), files, chunksize=64))


def dynamic_imports(graph: Graph) -> set[tuple[str, str]]:
    """Each file's dynamic imports the graph can't follow, by the call that makes them."""
    return {(path, call) for path, facts in graph.facts.items() for call in facts.dynamic}


@dataclass
class Selection:
    """The test files a change selects, or None for every one; `why` names each input that
    reran everything and the reason."""

    tests: frozenset[str] | None
    why: dict[str, str]


def _rerun(path: str, exact: bool) -> str | None:
    for listed, reason in RERUN_EVERYTHING:
        if listed == path if exact else (listed.endswith("/") and path.startswith(listed)):
            return reason
    return None


def select(changed: list[str], root: Path, graph: Graph | None = None) -> Selection:
    """The test files `changed` can reach, in the tree at `root`."""
    why: dict[str, str] = {}
    modules: list[str] = []
    as_text: list[str] = []
    named: list[str] = []
    for path in changed:
        if ci_changes.is_docs(path) or ci_changes.is_desktop_only(path):
            continue
        if path in NAMED_ONLY:
            named.append(path)
        elif reason := _rerun(path, exact=True):
            why[path] = reason
        elif module_names(path):
            modules.append(path)
        elif path.startswith(TOOLING) or path.startswith(tuple(READ_AS_TEXT)):
            as_text.append(path)
        else:
            why[path] = _rerun(path, exact=False) or CANT_PLACE
    if why:
        return Selection(None, why)
    if not modules and not as_text and not named:
        return Selection(frozenset(), why)
    graph = graph or Graph.build(root)
    starts: set[str] = set()
    for path in modules:
        starts |= {path} | {f"module:{name}" for name in module_names(path)}
    for path in modules + as_text:
        starts |= graph.readers(path)
    reached = graph.reached_from(starts) | _named(graph, named)
    return Selection(
        frozenset(path for path in reached if is_test(path) and path in graph.facts), why
    )


def _named(graph: Graph, named: list[str]) -> set[str]:
    """What reaches the code outside the engine that names one of `named` (NAMED_ONLY)."""
    names = {path.rsplit("/", 1)[-1] for path in named}
    naming = {
        file
        for file, facts in graph.facts.items()
        if not file.startswith(ENGINE) and file != DEALS_ONLY and names & facts.segments
    }
    return graph.reached_from(naming, skip=frozenset({DEALS_ONLY}))


def plan(chosen: frozenset[str] | None, durations: dict[str, float]) -> list[dict[str, str]]:
    """ci.yml's engine test shards for `chosen` (None: every file): each entry's `tests` are the
    arguments `scripts/check python-tests` takes. A selection of half the suite's time or more
    runs every shard; a smaller one gets shards of at most half a full shard's time, the slowest
    file first into the lightest shard."""
    every = [
        {"shard": str(i), "name": f"{i}/{SHARDS}", "tests": f"--shard={i}/{SHARDS}"}
        for i in range(1, SHARDS + 1)
    ]
    if chosen is None:
        return every
    if not chosen:
        return []
    known = sorted(durations.values())
    if not known:  # no times to weigh the selection against the suite or balance it by
        return [{"shard": "1", "name": "1/1 selected", "tests": " ".join(by_folder(chosen))}]
    middling = known[len(known) // 2]  # a file with no time yet counts as a middling one
    seconds = {path: durations.get(path, middling) for path in chosen}
    suite = sum(known)
    total = sum(seconds.values())
    if total * 2 >= suite:
        return every
    count = min(SHARDS, max(1, math.ceil(total / (suite / SHARDS / 2))))
    shards: list[list[str]] = [[] for _ in range(count)]
    totals = [0.0] * count
    for path in sorted(chosen, key=lambda path: (-seconds[path], path)):
        lightest = totals.index(min(totals))
        shards[lightest].append(path)
        totals[lightest] += seconds[path]
    return [
        {"shard": str(i), "name": f"{i}/{count} selected", "tests": " ".join(by_folder(files))}
        for i, files in enumerate(shards, 1)
    ]


def by_folder(paths: Iterable[str]) -> list[str]:
    """`paths` as pytest collects a folder: each folder's files together, its own before its
    subfolders'. pytest 9 loses a folder's conftest fixtures for a file of it collected after a
    file of its parent folder that came after another file of it (run 44932821562, PR #490)."""
    return sorted(paths, key=lambda path: (path.split("/")[:-1], path))


def durations_at(root: Path) -> dict[str, float]:
    path = root / DURATIONS
    return json.loads(path.read_text()) if path.is_file() else {}


def shards_for(changed: list[str] | None, root: Path) -> list[dict[str, str]]:
    """The shards a change runs: every one for no list of changes (the merge queue, a diff
    that can't be read) or an empty one, else the selection's. Prints what it chose."""
    if not changed:
        return plan(None, {})
    selection = select(changed, root)
    for path, reason in selection.why.items():
        print(f"selected_tests: {path} reruns everything: {reason}")
    shards = plan(selection.tests, durations_at(root))
    if selection.tests is not None:
        print(f"selected_tests: {len(selection.tests)} test files in {len(shards)} shards")
        for path in sorted(selection.tests):
            print(f"  {path}")
    return shards


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


def replay(root: Path, count: int) -> None:
    """What each of the last `count` merged PRs would have run, by the graph of today's tree."""
    merged = json.loads(
        subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--state",
                "merged",
                "--limit",
                str(count),
                "--json",
                "number,mergeCommit",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    graph = Graph.build(root)
    durations = durations_at(root)
    suite = sum(durations.values())
    for pr in merged:
        commit = pr["mergeCommit"]["oid"]
        try:
            changed = _git(root, "diff", "--name-only", "--no-renames", f"{commit}^1", commit)
        except subprocess.CalledProcessError:
            print(f"#{pr['number']}: its merge {commit} isn't here; fetch origin main")
            continue
        changed = changed.split()
        if not ci_changes.jobs_for(changed)["python-tests"]:
            print(f"#{pr['number']}: no engine tests")
            continue
        selection = select(changed, root, graph)
        if selection.tests is None:
            print(f"#{pr['number']}: everything ({next(iter(selection.why))})")
            continue
        shards = plan(selection.tests, durations)
        if shards and shards[0]["tests"].startswith("--shard="):
            print(f"#{pr['number']}: {len(selection.tests)} files, every shard")
            continue
        longest = max(sum(durations.get(f, 0) for f in s["tests"].split()) for s in shards)
        print(
            f"#{pr['number']}: {len(selection.tests)} files in {len(shards)} shards, the longest "
            f"{longest:.0f}s of test time (a full shard: {suite / SHARDS:.0f}s)"
        )


def main(argv: list[str]) -> int:
    root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    for arg in argv:
        if arg.startswith("--replay="):
            replay(root, int(arg.removeprefix("--replay=")))
            return 0
    base = _git(root, "merge-base", "HEAD", "origin/main").strip()
    changed = _git(root, "diff", "--name-only", "--no-renames", base).split()
    changed += _git(root, "ls-files", "--others", "--exclude-standard").split()
    selection = select(changed, root)
    if selection.tests is None:
        for path, reason in selection.why.items():
            print(f"{path}: reruns everything: {reason}")
    elif selection.tests:
        print("scripts/test.sh " + " ".join(by_folder(selection.tests)) + " -q -n 4")
    else:
        print("selected_tests: the change reaches no engine test")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
