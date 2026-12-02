"""selected_tests picks the engine test files a pull request's change can reach: Python by the
import graph, the tooling folders' other files by the code that reads them, an input that changes
no test by the tests of the code that names it, and everything for an input on its
rerun-everything list or one it can't place."""

import ast
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest
import selected_tests
from ci_changes import write_outputs
from selected_tests import (
    GIT_LISTS,
    KNOWN_DYNAMIC,
    READ_AS_TEXT,
    RERUN_EVERYTHING,
    TOOLING,
    Graph,
    dynamic_imports,
    plan,
    select,
)

ROOT = Path(__file__).resolve().parents[2]


def tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


ENGINE = {
    "atlas/__init__.py": "",
    "atlas/store/__init__.py": "",
    "atlas/store/db.py": "def connect():\n    return 1\n",
    "atlas/store/notes.py": "from atlas.store import db\n",
    "atlas/mail.py": "def send():\n    return 2\n",
    "atlas/lazy.py": "def later():\n    from atlas import mail\n    return mail\n",
    "tests/conftest.py": "",
    "tests/store/test_notes.py": "from atlas.store.notes import db\n",
    "tests/test_mail.py": "import atlas.mail\n",
    "tests/test_lazy.py": "from atlas.lazy import later\n",
    "tests/test_alone.py": "def test_nothing():\n    pass\n",
}


def selected(root: Path, *changed: str) -> set[str]:
    chosen = select(list(changed), root).tests
    assert chosen is not None, "expected a narrowed selection, not everything"
    return set(chosen)


def test_a_test_importing_a_changed_module_directly_or_through_another_is_selected(
    tmp_path: Path,
) -> None:
    root = tree(tmp_path, ENGINE)

    assert selected(root, "atlas/store/db.py") == {"tests/store/test_notes.py"}
    assert selected(root, "atlas/mail.py") == {"tests/test_mail.py", "tests/test_lazy.py"}


def test_a_changed_test_file_is_selected_and_a_deleted_one_is_not(tmp_path: Path) -> None:
    root = tree(tmp_path, ENGINE)

    assert selected(root, "tests/test_alone.py") == {"tests/test_alone.py"}
    assert selected(root, "tests/test_gone.py") == set()


def test_importing_a_module_runs_its_packages_init(tmp_path: Path) -> None:
    root = tree(tmp_path, ENGINE)

    assert selected(root, "atlas/store/__init__.py") == {"tests/store/test_notes.py"}


def test_a_conftest_reaches_the_tests_below_it_and_what_it_imports_reaches_them_too(
    tmp_path: Path,
) -> None:
    root = tree(
        tmp_path,
        ENGINE
        | {"tests/store/conftest.py": "from atlas import mail\n", "tests/store/test_x.py": ""},
    )

    assert selected(root, "tests/store/conftest.py") == {
        "tests/store/test_notes.py",
        "tests/store/test_x.py",
    }
    assert selected(root, "atlas/mail.py") == {
        "tests/test_mail.py",
        "tests/test_lazy.py",
        "tests/store/test_notes.py",
        "tests/store/test_x.py",
    }


@pytest.mark.parametrize(
    "spelled",
    [
        'monkeypatch.setattr("atlas.mail.send", lambda: 3)\n',
        'pytest_plugins = ["atlas.mail"]\n',
        'importlib.import_module("atlas.mail")\n',
        'importlib.import_module(f"atlas.{name}")\n',
    ],
    ids=["a patch target", "a plugin", "a dynamic import", "an import by prefix"],
)
def test_a_module_named_in_a_string_counts_as_imported(tmp_path: Path, spelled: str) -> None:
    root = tree(tmp_path, ENGINE | {"tests/test_spelled.py": spelled})

    assert "tests/test_spelled.py" in selected(root, "atlas/mail.py")


def test_listing_a_packages_modules_imports_every_one(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        ENGINE
        | {
            "tests/test_every.py": (
                "import pkgutil\nfrom atlas import store\n"
                "for found in pkgutil.iter_modules(store.__path__):\n    pass\n"
            )
        },
    )

    assert "tests/test_every.py" in selected(root, "atlas/store/db.py")


def test_a_deleted_module_selects_the_tests_that_still_import_it(tmp_path: Path) -> None:
    root = tree(tmp_path, ENGINE | {"tests/test_stale.py": "from atlas.gone import thing\n"})

    assert selected(root, "atlas/gone.py") == {"tests/test_stale.py"}


def test_a_module_loaded_by_its_scripts_folder_resolves_there(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        ENGINE
        | {
            "scripts/release.py": "ROOT = 1\n",
            "tests/scripts/test_release.py": "from release import ROOT\n",
        },
    )

    assert selected(root, "scripts/release.py") == {"tests/scripts/test_release.py"}


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "uv.lock",
        "tests/waits.py",
        "tests/conftest.py",
        ".github/workflows/ci.yml",
        ".github/actions/desktop-packages/action.yml",
        ".github/dependabot.yml",
        "desktop/canvas/compile.mjs",
        "cloud_computer/wire.json",
    ],
)
def test_an_input_on_the_rerun_everything_list_runs_everything_and_says_why(
    tmp_path: Path, path: str
) -> None:
    root = tree(tmp_path, ENGINE)

    selection = select([path, "atlas/mail.py"], root)

    assert selection.tests is None
    assert path in selection.why


@pytest.mark.parametrize(
    "path",
    ["atlas/harness/chat_prompt.md", "atlas/store/migrations/x.sql", "skills/a/SKILL.md", "NEW"],
    ids=["a prompt", "a migration", "a bundled skill", "a path nothing names"],
)
def test_a_file_the_graph_cant_place_runs_everything(tmp_path: Path, path: str) -> None:
    root = tree(tmp_path, ENGINE)

    assert select([path], root).tests is None


TEXT_READERS = ENGINE | {
    "tests/skills/test_ui_map.py": (
        'APP = Path(__file__).resolve().parents[2] / "desktop" / "src" / "renderer" / "app"\n'
        'list(APP.rglob("*.tsx"))\n'
    ),
    "tests/store/test_templates.py": (
        "(Path(__file__).resolve().parents[2]\n"
        ' / "desktop/src/renderer/app/routines/templates.ts").read_text()\n'
    ),
    "scripts/budgets.py": (
        'BUDGETS = Path(__file__).resolve().parents[1] / ".github" / "ci-budgets.json"\n'
    ),
    "tests/scripts/test_budgets.py": "import budgets\n",
    "tests/scripts/test_workflows.py": (
        'WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"\n'
        'list(WORKFLOWS.glob("*.yml"))\n'
    ),
    "tests/skills/import_checks.py": (
        'NOTICES = Path(__file__).parents[2] / "THIRD_PARTY_NOTICES.md"\nNOTICES.read_text()\n'
    ),
    "tests/skills/test_imported.py": "from tests.skills import import_checks\n",
    "tests/scripts/test_ownership.py": (
        'OWN = Path(__file__).parents[2] / "cloud_computer/cloud_computer/own.py"\n'
    ),
}
APP_READERS = {"tests/skills/test_ui_map.py", "tests/store/test_templates.py"}
WORKFLOW_READERS = {"tests/scripts/test_budgets.py", "tests/scripts/test_workflows.py"}


@pytest.mark.parametrize(
    ("path", "readers"),
    [
        ("desktop/src/renderer/app/home/Home.tsx", APP_READERS),
        ("desktop/src/renderer/app/routines/templates.ts", APP_READERS),
        (".github/workflows/explore.yml", WORKFLOW_READERS),
        (".github/ci-budgets.json", WORKFLOW_READERS),
        ("THIRD_PARTY_NOTICES.md", {"tests/skills/test_imported.py"}),
        ("cloud_computer/cloud_computer/moving_in.py", {"tests/scripts/test_ownership.py"}),
    ],
)
def test_an_input_only_tests_read_as_text_selects_the_tests_that_read_it(
    tmp_path: Path, path: str, readers: set[str]
) -> None:
    root = tree(tmp_path, TEXT_READERS)

    assert selected(root, path) == readers


@pytest.mark.parametrize(
    "spelled",
    ['scan(ROOT, under=".github")\n', 'config.write(f".github: {address}\\n")\n'],
    ids=["a keyword's value", "an f-string's words"],
)
def test_a_top_folder_spelled_as_a_word_anywhere_counts_as_read(
    tmp_path: Path, spelled: str
) -> None:
    root = tree(tmp_path, ENGINE | {"tests/test_spells.py": spelled})

    assert "tests/test_spells.py" in selected(root, ".github/workflows/explore.yml")


def test_docs_and_the_desktops_own_files_select_no_tests(tmp_path: Path) -> None:
    root = tree(tmp_path, ENGINE)

    assert select(["docs/x.md", "desktop/src/main/index.ts", "AGENTS.md"], root).tests == (
        frozenset()
    )


TOOLING_TREE = ENGINE | {
    "scripts/check_docs.py": "def check():\n    return 1\n",
    "tests/scripts/test_check_docs.py": "from check_docs import check\n",
    "tests/scripts/test_seeds.py": 'SKILL = ROOT / ".claude" / "skills" / "verify-atlas"\n',
    "tests/evals/test_cases.py": 'CASES = ROOT / "evals" / "routing" / "cases.json"\n',
    "atlas/coding.py": 'HOME = "~/.claude"\nEVALS = "evals"\n',
    "tests/test_coding.py": "from atlas import coding\n",
}


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        pytest.param(
            ".claude/skills/verify-atlas/seed-x.py",
            {"tests/scripts/test_seeds.py"},
            id="a verify-atlas seed, by the tests that spell the folder",
        ),
        pytest.param(
            "evals/routing/cases.json",
            {"tests/evals/test_cases.py"},
            id="an eval's cases",
        ),
        pytest.param(
            "scripts/health/brief.md",
            {"tests/scripts/test_check_docs.py"},
            id="a script's sibling, by the tests of the scripts beside it",
        ),
    ],
)
def test_a_tooling_file_selects_the_tests_that_read_it_and_never_the_engines(
    tmp_path: Path, changed: str, expected: set[str]
) -> None:
    root = tree(tmp_path, TOOLING_TREE)

    assert selected(root, changed) == expected


def test_a_tooling_file_a_test_walks_the_repo_for_selects_that_test(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        TOOLING_TREE
        | {"tests/test_every_doc.py": 'ROOT = Path(__file__).parents[1]\nROOT.rglob("*.md")\n'},
    )

    assert "tests/test_every_doc.py" in selected(root, "scripts/health/brief.md")


# Each way a file takes the working folder, which is the repo's root where tests and scripts run.
WORKING_FOLDERS = {
    "Path.cwd()": "Path.cwd()",
    "os.getcwd()": "Path(os.getcwd())",
    'Path(".")': 'Path(".")',
    "Path()": "Path()",
    'abspath(".")': 'Path(os.path.abspath("."))',
    "os.curdir": "Path(os.curdir)",
    "git's top level": (
        'Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True)'
        ".stdout.strip())"
    ),
    "pytest's root": "pytestconfig.rootpath",
}
# The changed file sits outside scripts/, where the root's module lives, so only the walk can
# select the test that walks it.
OUTSIDE_SCRIPTS = "evals/routing/cases.json"


@pytest.mark.parametrize(
    ("root_module", "walker"),
    [
        pytest.param(
            "ROOT = Path(__file__).resolve().parent.parent\n",
            'from release import ROOT\n(ROOT / "tests").rglob("*.py")\n',
            id="through a root it imports from a module that climbs there",
        ),
        pytest.param(
            'ROOT = Path(__file__).resolve().parent.parent\nTESTS = ROOT / "tests"\n',
            'from release import TESTS\nTESTS.rglob("*.py")\n',
            id="through a name it imports that holds a climbed root",
        ),
        pytest.param(
            "ROOT = Path(__file__).resolve().parent.parent\n",
            'import release\nlist(release.ROOT.rglob("*.json"))\n',
            id="through a module it imports whole, whose climbed root it uses as an attribute",
        ),
        pytest.param(
            "ROOT = Path(__file__).absolute().parent.parent\n",
            'from release import ROOT\nlist(ROOT.rglob("*.json"))\n',
            id="through a root it imports, climbed to from its absolute path",
        ),
        pytest.param(
            "",
            'ROOT = Path(__file__).absolute().parents[1]\nlist(ROOT.rglob("*.json"))\n',
            id="through a climb from its absolute path",
        ),
        pytest.param(
            "ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n",
            'from release import ROOT\nlist(Path(ROOT).rglob("*.json"))\n',
            id="through a root it imports, climbed to by dirname",
        ),
        pytest.param(
            "",
            "ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))\n"
            'list(Path(ROOT).rglob("*.json"))\n',
            id="through a climb by dirname",
        ),
        pytest.param(
            "",
            'list((Path(__file__).parent / "..").rglob("*.json"))\n',
            id="through a climb spelled as .. below its own folder",
        ),
        *(
            pytest.param(
                f"ROOT = {made}\n",
                'from release import ROOT\nROOT.rglob("*.md")\n',
                id=f"through a root it imports, made by {form}",
            )
            for form, made in WORKING_FOLDERS.items()
        ),
        *(
            pytest.param("", f'HERE = {made}\nlist(HERE.rglob("*.md"))\n', id=f"through {form}")
            for form, made in WORKING_FOLDERS.items()
        ),
        pytest.param(
            "",
            'os.walk(".")\n',
            id="through a listing of the working folder by its name",
        ),
        pytest.param(
            "",
            'subprocess.run(["git", "ls-files"], check=True)\n',
            id="through git run where the tests run",
        ),
    ],
)
def test_a_file_that_walks_from_the_root_reads_every_file(
    tmp_path: Path, root_module: str, walker: str
) -> None:
    root = tree(
        tmp_path,
        TOOLING_TREE | {"scripts/release.py": root_module, "tests/test_walks.py": walker},
    )

    assert "tests/test_walks.py" in selected(root, OUTSIDE_SCRIPTS)


@pytest.mark.parametrize(
    "lookalike",
    [
        pytest.param(
            'ROOT = "1791558000.000100"\nlist(home.glob("slack-*.json"))\n',
            id="a Slack thread named ROOT",
        ),
        pytest.param(
            'REPOSITORY = "/acme/private.git"\n'
            'subprocess.run(["git", "ls-tree", "-r", "main"], cwd=scratch)\n',
            id="git listing its own scratch repo",
        ),
    ],
)
def test_a_file_that_only_looks_like_it_walks_from_the_root_reads_nothing(
    tmp_path: Path, lookalike: str
) -> None:
    root = tree(tmp_path, TOOLING_TREE | {"tests/test_lookalike.py": lookalike})

    assert "tests/test_lookalike.py" not in selected(root, "scripts/health/brief.md")


@pytest.mark.parametrize(
    "engine",
    [
        'Path(__file__).resolve().parents[2] / "atlas"',
        'Path(__file__).parent.parent.parent / "atlas"',
        'Path(__file__)\n    .parents[2]\n    .joinpath("atlas")',
        "Path(atlas.store.__file__).parent.parent",
    ],
    ids=["by parents[n]", "by .parent", "over several lines", "from another module's place"],
)
def test_a_folder_a_test_climbs_to_and_walks_selects_that_test(tmp_path: Path, engine: str) -> None:
    root = tree(
        tmp_path,
        ENGINE
        | {
            "tests/store/test_every_module.py": (
                f'import atlas.store\nlist(({engine}).rglob("*.py"))\n'
            )
        },
    )

    assert "tests/store/test_every_module.py" in selected(root, "atlas/mail.py")
    assert "tests/store/test_every_module.py" not in selected(root, "tests/store/test_notes.py")


# scripts/shard_parts.py as it is: it lists every test file by name to deal them into processes,
# reads the shard times, and every test imports it through tests/conftest.py.
DEALING = ENGINE | {
    "scripts/shard_parts.py": (
        "ROOT = Path(__file__).resolve().parent.parent\n"
        'DURATIONS = ROOT / "tests" / "durations.json"\n'
        '(ROOT / "tests").rglob("test_*.py")\n'
    ),
    "tests/conftest.py": "from shard_parts import deal\n",
    "tests/durations.json": "{}",
    "tests/scripts/test_shard_parts.py": "import shard_parts\n",
    "scripts/brief.md": "",
    "scripts/briefs.py": "BRIEF = 'brief.md'\n",
    "tests/scripts/test_briefs.py": "import briefs\n",
}


def test_a_file_that_lists_test_files_by_name_reads_none_of_them(tmp_path: Path) -> None:
    root = tree(tmp_path, DEALING)

    assert selected(root, "scripts/brief.md") == {"tests/scripts/test_briefs.py"}
    assert selected(root, "atlas/mail.py") == {"tests/test_mail.py", "tests/test_lazy.py"}


def test_the_shard_times_select_only_the_tests_of_the_code_that_names_them(
    tmp_path: Path,
) -> None:
    # They deal the test files into shards and change no test; tests/conftest.py deals by them
    # too, and every test imports it.
    root = tree(tmp_path, DEALING)

    assert selected(root, "tests/durations.json") == {"tests/scripts/test_shard_parts.py"}


DURATIONS = {f"tests/test_{n}.py": float(n) for n in range(1, 41)}


def test_a_few_files_run_in_one_shard_and_more_spread_by_their_times() -> None:
    few = plan(frozenset({"tests/test_1.py", "tests/test_2.py"}), DURATIONS)
    assert [entry["tests"] for entry in few] == ["tests/test_1.py tests/test_2.py"]

    some = sorted(f"tests/test_{n}.py" for n in range(20, 41, 2))
    shards = plan(frozenset(some), DURATIONS)
    totals = [sum(DURATIONS[name] for name in entry["tests"].split()) for entry in shards]
    assert sorted(name for entry in shards for name in entry["tests"].split()) == some
    assert len(shards) > 1
    assert max(totals) - min(totals) <= max(DURATIONS.values())


def test_a_shard_lists_each_folders_files_together_its_own_before_its_subfolders() -> None:
    # pytest 9 loses tests/api/conftest.py's fixtures for a tests/api file collected after a file
    # of tests/ itself that came after another tests/api file (run 44932821562 on PR #490).
    times = {
        "tests/api/test_slow.py": 30.0,
        "tests/test_mid.py": 20.0,
        "tests/api/test_quick.py": 1.0,
    }
    times |= {f"tests/test_{n}.py": 100.0 for n in range(10)}

    [shard] = plan(frozenset(list(times)[:3]), times)

    assert shard["tests"].split() == [
        "tests/test_mid.py",
        "tests/api/test_quick.py",
        "tests/api/test_slow.py",
    ]


def test_half_the_suites_time_or_more_runs_every_shard() -> None:
    most = frozenset(f"tests/test_{n}.py" for n in range(15, 41))

    for chosen in (most, None):
        shards = plan(chosen, DURATIONS)
        assert [entry["tests"] for entry in shards] == [f"--shard={i}/8" for i in range(1, 9)]


def test_no_tests_selected_plans_no_shard() -> None:
    assert plan(frozenset(), DURATIONS) == []


def test_the_outputs_run_the_engines_tests_only_when_a_shard_is_planned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    write_outputs({"python-tests": True, "desktop": True}, [])
    written = dict(line.split("=", 1) for line in output.read_text().splitlines())

    assert written["python-tests"] == "false"
    assert written["desktop"] == "true"
    assert json.loads(written["python-tests-shards"]) == []


# The real repo: what the selection rests on still holds.


def test_every_dynamic_import_the_graph_cant_resolve_is_known_and_says_how_it_is_covered() -> None:
    found = dynamic_imports(Graph.build(ROOT))

    assert found == set(KNOWN_DYNAMIC), (
        "A dynamic import the graph can't follow: add it to KNOWN_DYNAMIC with how its target is "
        "reached, or make it name its module as a string."
    )


CLIMBS = re.compile(
    r"__file__\)+(?:\.(?:resolve|absolute)\(\))?\.(?:parents\[[1-9]\]|parent\.parent)"
    r"|dirname\([\w.]*dirname\([\w.(]*__file__"
)


def test_the_engine_reaches_outside_its_package_only_through_atlas_paths() -> None:
    # So the tooling folders' files, which atlas/paths.py never names, can't be read by the engine:
    # its paths come from atlas.paths (AGENTS.md), and only these climb from their own file.
    # declarations.py climbs only to print where a tool registered, never to read a file;
    # trace_command.py only to refuse writing `atlas trace misses`' cases into the repo's evals/.
    climbing = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "atlas").rglob("*.py")
        if CLIMBS.search(path.read_text())
    }
    paths = (ROOT / "atlas" / "paths.py").read_text()

    assert climbing <= {
        "atlas/paths.py",
        "atlas/tools/declarations.py",
        "atlas/trace_command.py",
    }, climbing
    for folder in TOOLING:
        assert f'"{folder.split("/")[0]}"' not in paths, folder


def test_the_engine_names_no_input_only_tests_read_as_text() -> None:
    # The engine reaches outside atlas/ only through atlas/paths.py (the test above), and every
    # test loads the engine, so an input it names there must rerun everything.
    paths = (ROOT / "atlas" / "paths.py").read_text()
    named = {
        "/".join(re.findall(r'"([^"]+)"', chain))
        for chain in re.findall(r'"[^"\n]+"(?:\s*/\s*"[^"\n]+")*', paths)
    }
    exact = {path for path, _ in RERUN_EVERYTHING}

    for entry in READ_AS_TEXT:
        clashing = {
            name
            for name in named
            if entry.startswith(f"{name}/") or (f"{name}/".startswith(entry) and name not in exact)
        }
        assert not clashing, (entry, clashing)


CLOUD_COMPUTER_IMPORT = re.compile(r"^\s*(?:from|import) cloud_computer\b", re.MULTILINE)


def test_no_engine_test_loads_the_cloud_computers_own_code() -> None:
    # Its files select only the tests that read them as text (READ_AS_TEXT): the import graph
    # doesn't follow its package. So no test or engine module may import it, by a statement or by
    # a name in a string, nor import a file that does; and a file importing it must be one no
    # other file imports by its bare name (with its folder on sys.path) or loads by a path naming
    # it.
    graph = Graph.build(ROOT)
    importing = {
        path
        for path, facts in graph.facts.items()
        if CLOUD_COMPUTER_IMPORT.search((ROOT / path).read_text())
        or any(name.split(".")[0] == "cloud_computer" for name in facts.names)
    }
    stems = {Path(path).stem for path in importing}
    names = {Path(path).name for path in importing}
    loading = {
        path for path in graph.reached_from(importing) if path.startswith(("tests/", "atlas/"))
    }

    assert importing
    assert not loading, f"engine tests or engine modules load the cloud computer's code: {loading}"
    for path, facts in graph.facts.items():
        if path in importing:
            continue
        bare = {name.split(".")[0] for name in facts.names}
        assert not (stems & bare or names & facts.segments), path


def test_every_path_on_the_rerun_everything_list_exists() -> None:
    for path, why in RERUN_EVERYTHING:
        assert why
        assert (ROOT / path.rstrip("/")).exists(), path


# Files that list with git but start every command in a folder they were given, which the
# selection reads as listing that folder and not the repo; each says what that folder is.
GIT_IN_A_FOLDER_OF_ITS_OWN = {
    "tests/fakes/fake_github_git.py": "the bare repo the fake makes in a scratch folder",
}


def test_every_file_whose_git_lists_a_folder_of_its_own_is_known() -> None:
    graph = Graph.build(ROOT)
    elsewhere = {
        path
        for path, facts in graph.facts.items()
        if GIT_LISTS.search((ROOT / path).read_text()) and "" not in facts.walks
    }

    assert elsewhere == set(GIT_IN_A_FOLDER_OF_ITS_OWN), (
        "A file that lists with git in a folder it was given: check that folder is never the "
        "repo and add it here, or give its git no folder so it counts as listing the repo."
    )


# Files that list files and name a root, yet the selection reads as walking no folder of the repo
# or only their own; each says what it lists. A root the rule can't follow (one a function
# returns, say) would land here too, and belongs in the rule instead.
ROOT_LIKE = re.compile(r"ROOT|REPO")
LISTS_NO_REPO_FOLDER_BUT_ITS_OWN = {
    "tests/api/test_slack_events.py": "its ROOT is a Slack thread; it lists a throwaway home",
    "tests/fakes/fake_github_git.py": "its git lists the bare repo it makes in a scratch folder",
    "infra/cloud-computer/project_storage.py": "its ROOT is the machine's /data/projects",
    "tests/test_waits_fail_only_on_a_hang.py": "it lists its own folder, tests/",
}


def _names_a_root(text: str) -> bool:
    """The file names its own place (`__file__`), or binds, imports or uses a name like ROOT."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names |= {node.name.rpartition(".")[2], node.asname or ""}
        elif isinstance(node, ast.arg):
            names.add(node.arg)
    return "__file__" in names or any(ROOT_LIKE.search(name) for name in names)


def test_every_file_that_lists_files_and_names_a_root_yet_walks_no_repo_folder_is_known() -> None:
    graph = Graph.build(ROOT)
    walking_none = {
        path
        for path, facts in graph.facts.items()
        if not path.startswith("atlas/")
        and facts.lists_files
        and facts.walks <= {path.rpartition("/")[0]}
        and _names_a_root((ROOT / path).read_text())
    }

    assert walking_none == set(LISTS_NO_REPO_FOLDER_BUT_ITS_OWN), (
        "A file that lists files and names a root, but the selection sees it walk no folder of "
        "the repo: teach scripts/selected_tests.py where that root lands, or, if it is never the "
        "repo, add the file here with what it is."
    )


def test_no_code_every_test_imports_reads_every_file() -> None:
    # Code that walks the repo reads every file as text, so whatever reaches it is selected by any
    # change; reached from tests/conftest.py, that is every test file.
    graph = Graph.build(ROOT)
    walkers = [path for path, facts in graph.facts.items() if "" in facts.walks]

    assert walkers
    for path in walkers:
        assert "tests/conftest.py" not in graph.reached_from({path}), path


def test_reading_a_large_tree_starts_no_more_workers_than_the_cpus_it_may_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A runner slot on our CI machine may use 12 of its 96 CPUs (infra/ci-runner/setup.sh): a
    # worker per CPU of the machine ran the slot out of memory.
    started: list[int | None] = []

    class Recorded(ProcessPoolExecutor):
        def __init__(self, max_workers: int | None = None) -> None:
            started.append(max_workers)
            super().__init__(max_workers)

    def two_cpus(pid: int) -> set[int]:
        return {0, 1}

    monkeypatch.setattr(os, "sched_getaffinity", two_cpus, raising=False)
    monkeypatch.setattr(selected_tests, "ProcessPoolExecutor", Recorded)
    files = {f"atlas/m{number}.py": "import atlas\n" for number in range(600)}
    root = tree(tmp_path, {"atlas/__init__.py": "", **files})

    graph = Graph.build(root)

    assert len(graph.facts) == 601
    assert started == [2], f"the pool was started for {started} workers, not the 2 CPUs allowed"
