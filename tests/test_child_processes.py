"""Every program the engine starts gets `paths.program_environment()`, never the engine's own
environment, which holds the server's keys (the Vault's among them): a child that inherited it
could hand them to anything it runs or parses."""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from atlas import paths
from atlas.harness import claude_subscription

ATLAS = Path(__file__).resolve().parents[1] / "atlas"
# The calls that start a program, by module and name, and by name on an event loop.
STARTS = {
    ("subprocess", name) for name in ("run", "Popen", "call", "check_call", "check_output")
} | {("asyncio", name) for name in ("create_subprocess_exec", "create_subprocess_shell")}
LOOP_STARTS = {"subprocess_exec", "subprocess_shell"}
# The os module's own ways to start a program, which always pass the whole environment or take
# one apart from `env=`.
OS_STARTS = ("system", "popen", "exec", "spawn", "posix_spawn", "fork")


def test_a_program_the_engine_starts_gets_no_secret_of_the_engines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("ATLAS_VAULT_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.setenv(name, "a-secret-value-12345")
    # What a program sees of the engine's own: its language, or on Windows its temporary folder.
    seen = "TEMP" if sys.platform == "win32" else "LANG"
    monkeypatch.setenv(seen, "en_US.UTF-8")

    given = paths.program_environment()

    assert given["PATH"] == paths.PROGRAMS
    assert given[seen] == "en_US.UTF-8"
    assert "a-secret-value-12345" not in given.values()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows's own folders")
def test_a_program_the_engine_starts_on_windows_finds_windows_and_the_users_folders() -> None:
    given = paths.program_environment()

    for name in ("SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA"):
        assert given[name] == os.environ[name], name
    found = subprocess.run(
        ["cmd", "/c", "echo %SystemRoot%& echo %TEMP%& where where"],
        capture_output=True,
        check=True,
        env=given,
    )
    assert [os.path.normcase(line) for line in found.stdout.decode().split()] == [
        os.path.normcase(os.environ["SYSTEMROOT"]),
        os.path.normcase(os.environ["TEMP"]),
        os.path.normcase(os.path.join(os.environ["SYSTEMROOT"], "System32", "where.exe")),
    ]


def test_the_users_claude_code_gets_no_secret_of_the_engines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The Agent SDK starts `claude` itself, with the engine's environment and `env` over it, so
    # what it must not see is emptied there.
    for name in ("ATLAS_VAULT_KEY", "OPENAI_API_KEY", "GOOGLE_CLIENT_SECRET", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "a-secret-value-12345")
    monkeypatch.setenv("LC_CTYPE", "UTF-8")

    given = {**os.environ, **claude_subscription.environment()}

    assert "a-secret-value-12345" not in given.values()
    assert given["ANTHROPIC_AUTH_TOKEN"] == ""
    assert (given["PATH"], given["LC_CTYPE"]) == (os.environ["PATH"], "UTF-8")


def _problem(node: ast.AST) -> str | None:
    """What's wrong with `node` as a way to start a program, if anything."""
    if isinstance(node, ast.ImportFrom) and node.module in ("subprocess", "asyncio"):
        hidden = [alias.name for alias in node.names if (node.module, alias.name) in STARTS]
        return f"imports {hidden} by name, out of this check's sight" if hidden else None
    if isinstance(node, ast.Import):
        aliased = [a.name for a in node.names if a.name in ("subprocess", "asyncio") and a.asname]
        return f"imports {aliased} under another name" if aliased else None
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    owner = node.func.value.id if isinstance(node.func.value, ast.Name) else None
    name = node.func.attr
    if owner == "os" and name.startswith(OS_STARTS):
        return f"os.{name} starts a program outside `env=`"
    if (owner, name) not in STARTS and name not in LOOP_STARTS:
        return None
    env = next((keyword.value for keyword in node.keywords if keyword.arg == "env"), None)
    if env is None:
        return "passes no env="
    if isinstance(env, ast.Constant) and env.value is None:
        return "passes env=None, the whole environment"
    if any(
        (isinstance(part, ast.Attribute) and part.attr == "environ")
        or (isinstance(part, ast.Name) and part.id == "environ")
        for part in ast.walk(env)
    ):
        return "builds env= from os.environ"
    return None


def test_every_program_the_engine_starts_names_its_environment() -> None:
    bare = [
        f"{path.relative_to(ATLAS.parent)}:{getattr(node, 'lineno', 0)} {problem}"
        for path in sorted(ATLAS.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if (problem := _problem(node))
    ]

    assert bare == [], (
        "These start a program with the engine's whole environment, its keys included: pass "
        f"env=paths.program_environment() (or a narrower one). {bare}"
    )


def test_only_a_process_family_leads_or_kills_a_process_group() -> None:
    grouping = {"start_new_session", "process_group", "preexec_fn"}
    found = [
        f"{path.relative_to(ATLAS.parent)}:{getattr(node, 'lineno', 0)}"
        for path in sorted(ATLAS.rglob("*.py"))
        if path != ATLAS / "process_families.py"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if (isinstance(node, ast.keyword) and node.arg in grouping)
        or (isinstance(node, ast.Attribute) and node.attr in {"killpg", "setsid", "setpgid"})
    ]

    assert found == [], (
        "A process group exists only on Mac and Linux: start a program that starts others with "
        f"atlas.process_families, a Job Object on Windows. {found}"
    )


@pytest.mark.parametrize(
    "source",
    [
        "subprocess.run(['ls'])",
        "subprocess.run(['ls'], env=None)",
        "subprocess.run(['ls'], env={**os.environ, 'A': '1'})",
        "subprocess.Popen(['ls'], env=os.environ.copy())",
        "loop.subprocess_exec(factory, 'ls')",
        "os.system('ls')",
        "os.execvp('ls', ['ls'])",
        "from subprocess import run",
        "import subprocess as sp",
    ],
)
def test_the_check_sees_each_way_to_hand_a_program_the_environment(source: str) -> None:
    assert any(_problem(node) for node in ast.walk(ast.parse(source)))


def test_the_check_lets_a_named_environment_through() -> None:
    source = "subprocess.run(['ls'], env=paths.program_environment())"
    assert not any(_problem(node) for node in ast.walk(ast.parse(source)))
