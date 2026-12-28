"""A push runs what CI's pull request run would check of its change, the part that fits a push
(ci_jobs.push_plan), and stops when one fails."""

import os
import shutil
import subprocess
from pathlib import Path

import check_changed
import pytest
from check_changed import RUNS, Change, Check, holding, lock_path, plan, ready_desktop

from tests.waits import HANG_GUARD

REPO = Path(__file__).resolve().parents[2]
COPIED = (
    ".githooks/hk",
    ".githooks/pre-commit",
    ".githooks/pre-push",
    "hk.pkl",
    "scripts/ci_jobs.py",
    "scripts/check",
    "scripts/check_changed.py",
    "scripts/check_changes.py",
    "scripts/check_docs.py",
    "scripts/desktop_packages.py",
    "scripts/affected_tests.py",
    "scripts/boundary_moves.py",
    "scripts/comment_width.py",
    "scripts/formal.py",
    "scripts/formal_covers.py",
    "scripts/glossary_words.py",
    "scripts/hand_rolled_waits.py",
    "scripts/scratch_links.py",
    "scripts/shard_parts.py",
    "scripts/prompt_sources.py",
    "scripts/structural_rules.py",
    "scripts/suppressions.py",
    "scripts/user_facing_words.py",
    "scripts/workaround_comments.py",
    "scripts/test.sh",
)
PYPROJECT = (
    '[tool.pyright]\ninclude = ["atlas", "tests"]\n\n'
    '[tool.importlinter]\nroot_package = "atlas"\n\n'
    '[[tool.importlinter.contracts]]\nname = "one layer"\ntype = "layers"\nlayers = ["atlas.a"]\n'
)
TYPED = ("atlas/", "tests/")


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def scratch(tmp_path: Path) -> Path:
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "config", "user.email", "test@example.com")
    git(work, "config", "user.name", "Test")
    for rel in COPIED:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, work / rel)
    write(work, "pyproject.toml", PYPROJECT)
    write(work, ".gitignore", "__pycache__/\n.pytest_cache/\n")
    write(work, "scripts/check_background_tasks.py", "")
    write(work, "scripts/check_clock_reads.py", "")
    write(work, "atlas/__init__.py", "")
    write(work, "atlas/a.py", "def one() -> int:\n    return 1\n")
    write(work, "docs/adr/2026-01-01-one.md", "# One\n")
    write(
        work,
        "tests/conftest.py",
        "def pytest_addoption(parser):\n"
        "    parser.addoption('--verify-test-files', action='store_true')\n",
    )
    write(work, "tests/test_a.py", 'def test_one() -> None:\n    assert len("a") == 1\n')
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    git(work, "config", "core.hooksPath", ".githooks")
    git(work, "switch", "-q", "-c", "change")
    return work


def env() -> dict[str, str]:
    return {**os.environ, "UV_PROJECT": str(REPO), "UV_NO_SYNC": "1"}


def push(work: Path, message: str = "change") -> subprocess.CompletedProcess[str]:
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", message)
    return subprocess.run(
        ["git", "push", "origin", "HEAD"],
        cwd=work,
        env=env(),
        capture_output=True,
        text=True,
        check=False,
    )


def pushed(work: Path) -> bool:
    return bool(git(work, "ls-remote", "origin", "refs/heads/change").strip())


def test_a_clean_change_is_pushed(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(
        work, "atlas/a.py", "def one() -> int:\n    return 1\n\n\ndef two() -> int:\n    return 2\n"
    )
    write(work, "tests/test_a.py", 'def test_two() -> None:\n    assert len("ab") == 2\n')
    result = push(work)
    assert result.returncode == 0, result.stdout + result.stderr
    assert pushed(work)


def test_a_type_error_stops_the_push(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "atlas/a.py", 'def one() -> int:\n    return "one"\n')
    result = push(work)
    assert result.returncode != 0
    assert not pushed(work)
    assert "check changed: failed: types" in result.stdout + result.stderr


def test_a_type_error_only_on_linux_stops_the_push_from_a_mac(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "atlas/a.py", "import fcntl\n\n\ndef one() -> int:\n    return fcntl.F_GETPATH\n")
    result = push(work)
    assert not pushed(work)
    assert "check changed: failed: types" in result.stdout + result.stderr


def test_a_function_past_its_length_stops_the_push(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "atlas/a.py", "def one() -> int:\n" + "    x = 1\n" * 100 + "    return x\n")
    result = push(work)
    assert not pushed(work)
    assert "atlas/a.py:1: one is 102 lines (limit 100, was 2)" in result.stdout + result.stderr
    assert "check changed: failed: change rules" in result.stdout + result.stderr


def test_a_broken_doc_link_stops_the_push(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "docs/notes.md", "See docs/adr/2026-01-01-two.md.\n")
    result = push(work)
    assert not pushed(work)
    output = result.stdout + result.stderr
    assert "docs/notes.md:1: docs/adr/2026-01-01-two.md does not exist" in output
    assert "check changed: failed: docs" in output


def test_a_failing_changed_test_stops_the_push(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "tests/test_a.py", 'def test_one() -> None:\n    assert len("a") == 2\n')
    result = push(work)
    assert not pushed(work)
    assert "check changed: failed: python tests" in result.stdout + result.stderr


def test_a_change_to_more_test_files_than_a_push_runs_leaves_them_to_ci(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    for number in range(21):
        write(work, f"tests/test_{number}.py", 'def test_it() -> None:\n    assert len("a") == 2\n')
    result = push(work)
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout + result.stderr
    assert "21 python tests changed, more than a push runs; CI runs them" in output


def test_a_push_from_a_worktree_runs_its_tests_outside_the_pushing_git_folder(
    tmp_path: Path,
) -> None:
    work = scratch(tmp_path)
    side = tmp_path / "side"
    git(work, "worktree", "add", "-q", str(side), "-b", "side", "main")
    write(
        side,
        "tests/test_a.py",
        "import os\n\n\ndef test_git_is_not_pointed_elsewhere() -> None:\n"
        '    assert "GIT_DIR" not in os.environ\n',
    )
    result = push(side)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_folders_tests_keep_its_fixtures_whatever_order_their_files_are_named_in(
    tmp_path: Path,
) -> None:
    work = scratch(tmp_path)
    git(work, "switch", "-q", "main")
    write(work, "atlas/b.py", "def removed_helper() -> int:\n    return 1\n")
    write(
        work,
        "tests/sub/conftest.py",
        "import pytest\n\n\n@pytest.fixture\ndef held() -> int:\n    return 1\n",
    )
    for name in ("b", "c"):
        write(
            work,
            f"tests/sub/test_{name}.py",
            f'def test_{name}(held: int) -> None:\n    assert held == len("removed_helper"[:1])\n',
        )
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "a folder with its own fixture")
    git(work, "-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    git(work, "switch", "-q", "change")
    git(work, "merge", "-q", "--ff-only", "main")
    write(work, "atlas/b.py", "def kept_helper() -> int:\n    return 1\n")
    write(work, "tests/sub/test_c.py", "def test_c(held: int) -> None:\n    assert held == 1\n")
    write(work, "tests/test_a.py", 'def test_two() -> None:\n    assert len("ab") == 2\n')

    check = subprocess.run(
        ["scripts/check", "changed"], cwd=work, env=env(), capture_output=True, text=True
    )

    assert check.returncode == 0, check.stdout + check.stderr
    assert "test files in " in check.stdout and "processes side by side" in check.stdout


def test_a_waiting_check_says_what_holds_the_lock_then_runs(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "tests/test_a.py", "def test_one() -> None:\n    assert 1 + 1 == 2\n")
    with holding(lock_path(work), "the other worktree's push"):
        check = subprocess.Popen(
            ["scripts/check", "changed"],
            cwd=work,
            env=env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        assert check.stdout is not None
        first = check.stdout.readline()
        assert "waiting for the other worktree's push" in first
        assert check.poll() is None
    rest, _ = check.communicate(timeout=HANG_GUARD)
    assert check.returncode == 0, first + rest


def test_docs_checks_finish_while_another_worktree_holds_the_lock(tmp_path: Path) -> None:
    work = scratch(tmp_path)
    write(work, "docs/notes.md", "A note.\n")
    with (
        holding(lock_path(work), "the other worktree's push"),
        subprocess.Popen(
            ["scripts/check", "changed"],
            cwd=work,
            env=env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as check,
    ):
        assert check.stdout is not None
        first = check.stdout.readline()
        if "waiting for" in first:
            check.terminate()
            pytest.fail(first)
        out, _ = check.communicate(timeout=HANG_GUARD)
        assert check.returncode == 0, out
        assert "passed (change rules, docs)" in first + out


def test_a_docs_only_change_runs_only_the_text_checks() -> None:
    assert plan(["docs/notes.md", "AGENTS.md"], TYPED) == {
        Check.CHANGE_RULES: ["docs/notes.md", "AGENTS.md"],
        Check.DOCS: ["docs/notes.md", "AGENTS.md"],
    }


def test_an_engine_change_runs_the_python_checks_on_its_files() -> None:
    changed = ["atlas/a.py", "tests/api/test_a.py", ".claude/hooks/x.py"]
    assert plan(changed, TYPED) == {
        Check.CHANGE_RULES: changed,
        Check.DOCS: changed,
        Check.PYTHON_FORMAT: changed,
        Check.PYTHON_LINT: changed,
        Check.TYPES: ["atlas/a.py", "tests/api/test_a.py"],
        Check.IMPORTS: ["atlas/a.py"],
        Check.BACKGROUND_TASKS: ["atlas/a.py"],
        Check.CLOCK_READS: ["atlas/a.py"],
        Check.FORMAL_COVERS: ["atlas/a.py"],
        Check.PYTHON_TESTS: ["tests/api/test_a.py"],
    }


def test_a_formal_models_change_runs_its_check() -> None:
    changed = ["formal/card_group_press/CardGroupPress.tla"]
    assert plan(changed, TYPED)[Check.FORMAL] == changed
    assert plan(changed, TYPED)[Check.FORMAL_COVERS] == changed


def test_formal_check_scopes_to_changed_models_and_runs_all_when_script_changes(
    tmp_path: Path,
) -> None:
    from check_changed import formal_models

    write(tmp_path, "formal/money/Money.tla", "")
    write(tmp_path, "formal/routines/Routines.tla", "")

    scoped = Change(tmp_path, "main", ["formal/money/Money.tla", "formal/money/breaks.json"])
    assert formal_models(scoped) == ["money"]

    whole = Change(tmp_path, "main", ["formal/money/Money.tla", "scripts/formal.py"])
    assert formal_models(whole) == []


def test_a_change_to_covers_json_alone_checks_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for model in ("money/Money.tla", "routines/Routines.tla"):
        write(tmp_path, f"formal/{model}", "")
    ran: list[list[str]] = []

    def run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> tuple[bool, str]:
        ran.append(command[2:])
        return True, ""

    monkeypatch.setattr(check_changed, "_run", run)

    def formal(*files: str) -> list[list[str]]:
        ran.clear()
        assert RUNS[Check.FORMAL](Change(tmp_path, "main", list(files))) == (True, "")
        return list(ran)

    assert formal("formal/money/covers.json", "formal/routines/covers.json") == []
    assert formal("formal/money/covers.json", "formal/routines/Routines.tla") == [
        ["check", "routines"]
    ]
    assert formal("formal/money/covers.json", "scripts/formal.py") == [["check"]]


def test_a_change_to_the_covers_check_runs_it_and_no_model() -> None:
    changed = ["scripts/formal_covers.py"]
    checks = plan(changed, TYPED)
    assert checks[Check.FORMAL_COVERS] == changed
    assert Check.FORMAL not in checks


def test_a_change_to_the_desktops_client_checks_the_models_that_describe_it() -> None:
    changed = ["desktop/src/shared/engine-client.ts"]
    assert plan(changed, TYPED)[Check.FORMAL_COVERS] == changed
    assert Check.FORMAL not in plan(changed, TYPED)


def test_a_desktop_change_runs_ci_s_desktop_checks_and_its_changed_tests() -> None:
    changed = ["desktop/src/a.ts", "desktop/tests/main/a.test.ts", "desktop/README.md"]
    assert plan(changed, TYPED) == {
        Check.CHANGE_RULES: changed,
        Check.DOCS: changed,
        Check.DESKTOP_STATIC: changed,
        Check.DESKTOP_TESTS: ["desktop/tests/main/a.test.ts"],
    }


def test_the_plan_runs_only_what_ci_would_run_for_the_change() -> None:
    read = ["desktop/src/renderer/app/Home.tsx", "tests/api/test_a.py"]
    alone = ["desktop/src/renderer/lib/x.ts", "tests/api/test_a.py"]
    assert plan(read, TYPED)[Check.PYTHON_TESTS] == ["tests/api/test_a.py"]
    assert plan(alone, TYPED)[Check.PYTHON_TESTS] == ["tests/api/test_a.py"]
    assert Check.DESKTOP_STATIC not in plan(["atlas/a.py"], TYPED)


def desktop_change(root: Path) -> Change:
    write(root, "desktop/tests/main/a.test.ts", "")
    write(root, "desktop/bun.lock", '{"lockfileVersion": 2, "packages": {}}')
    (root / "desktop" / "node_modules").mkdir()
    return Change(root, "main", ["desktop/tests/main/a.test.ts"])


def test_the_desktop_checks_use_the_pinned_bun_when_none_is_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pinned = tmp_path / "home" / ".bun" / "bin" / "bun"
    write(tmp_path, "home/.bun/bin/bun", '#!/bin/sh\necho "ran $*; nested $(command -v bun)"\n')
    pinned.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    change = desktop_change(tmp_path / "repo")

    bun, why = ready_desktop(change.root)
    passed, said = RUNS[Check.DESKTOP_TESTS](Change(change.root, "main", change.files, bun))

    assert (bun, why) == (pinned, "")
    assert passed
    assert f"ran run --silent test tests/main/a.test.ts; nested {pinned}" in said


def test_the_desktop_checks_start_from_a_tree_installed_afresh_when_it_holds_a_dropped_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    change = desktop_change(tmp_path / "repo")
    write(change.root, "desktop/node_modules/vitest/package.json", '{"name": "vitest"}')
    write(tmp_path, "bin/bun", '#!/bin/sh\necho "ran $*"\n')
    (tmp_path / "bin" / "bun").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")

    bun, _ = ready_desktop(change.root)
    passed, said = RUNS[Check.DESKTOP_STATIC](Change(change.root, "main", change.files, bun))

    out = capfd.readouterr().out
    assert "holds packages bun.lock doesn't (vitest): installing afresh" in out
    assert "ran install --frozen-lockfile" in out
    assert passed and said == "ran run --silent checks\n"
    assert not (change.root / "desktop" / "node_modules" / "vitest").exists()


def test_with_no_bun_at_all_a_desktop_check_fails_naming_the_install_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    change = desktop_change(tmp_path / "repo")

    assert ready_desktop(change.root)[1].startswith("bun is missing: node scripts/install-bun.mjs")
    for check in (Check.DESKTOP_STATIC, Check.DESKTOP_TESTS):
        passed, said = RUNS[check](change)
        assert not passed
        assert "bun is missing: node scripts/install-bun.mjs" in said
