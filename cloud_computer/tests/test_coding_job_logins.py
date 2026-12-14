"""A coding job's commands never see the user's GitHub or git credentials, so its coding agent
can't push past the server's push rules
(`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`)."""

import asyncio
import os
import subprocess
import time
from pathlib import Path
from typing import Any, ClassVar, NoReturn

import pytest

from cloud_computer import cli_logins, terminal
from cloud_computer.contracts_coding import CodingJobRequest, CodingJobStart
from cloud_computer.own_agent_jobs import OwnAgentJobs
from cloud_computer.own_agents import Outcome, Trouble
from cloud_computer.terminal import LocalTerminal

OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
GH_LOGIN = "gho_kept0123456789login"
STORED = "ghp_stored0123456789credential"
PASSED = "ghp_passed0123456789secret"
KEY = "sk-own-agent-key-0123456789"
SEEN = "~/coding-jobs/seen.txt"
LOOK = (
    "{ gh auth token; git config --global --get-all credential.helper;"
    ' cat "${XDG_CONFIG_HOME:-$HOME/.config}/git/credentials";'
    ' echo "GH_TOKEN=${GH_TOKEN:-} key=${OWN_KEY:-}"; } 2>&1'
)


class _Looking:
    agent: ClassVar[str] = "looking"
    name: ClassVar[str] = "Looking"
    key: ClassVar[str] = "OWN_KEY"
    needs_key: ClassVar[bool] = True
    secrets: ClassVar[tuple[str, ...]] = ("OWN_KEY",)

    def new_session(self) -> str:
        return "session-1"

    def command(self, *, directory: str, output: str, **_: object) -> str:
        seen = SEEN.replace("~", "$HOME", 1)
        done = f'echo \'{{"type": "done"}}\' >> "{output}"'
        return f'cd {directory} && mkdir -p "$HOME/coding-jobs" && {LOOK} > "{seen}"; {done}'

    def opening(self, said: list[dict[str, Any]], **_: object) -> list[dict[str, Any]]:
        return []

    def tell(
        self,
        said: list[dict[str, Any]],
        number: int,
        text: str,
        shown: object,
        model: str | None = None,
    ) -> list[dict[str, Any]]:
        del model
        return []

    def interrupt(self, said: list[dict[str, Any]], number: int) -> list[dict[str, Any]]:
        return []

    def answers(self, said: list[dict[str, Any]], answered: set[str]) -> list[Any]:
        return []

    def idle(self, said: list[dict[str, Any]], told: int) -> bool:
        return told == 0 or {"type": "done"} in said

    def session(self, said: list[dict[str, Any]]) -> str | None:
        return None

    def outcome(self, said: list[dict[str, Any]], *, stopped: bool) -> Outcome:
        return Outcome("done")

    def refused(self, said: list[dict[str, Any]]) -> Trouble | None:
        return None

    def messages(self, said: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return []


def _repository(home: Path) -> None:
    folder = home / "chats" / "Site" / "site"
    folder.mkdir(parents=True)
    who = {"GIT_AUTHOR_NAME": "Dana", "GIT_AUTHOR_EMAIL": "dana@example.com"}
    who |= {"GIT_COMMITTER_NAME": "Dana", "GIT_COMMITTER_EMAIL": "dana@example.com"}
    for arguments in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "1"]):
        subprocess.run(["git", *arguments], cwd=folder, check=True, env={**os.environ, **who})


def _signed_in(work: LocalTerminal) -> str:
    keep = (
        'mkdir -p "$GH_CONFIG_DIR" && printf'
        ' "github.com:\\n    oauth_token: %s\\n    user: dana\\n"'
        f' {GH_LOGIN} > "$GH_CONFIG_DIR/hosts.yml" && git config --global credential.helper store'
        f' && echo https://dana:{STORED}@github.com > "$XDG_CONFIG_HOME/git/credentials"'
    )
    kept = asyncio.run(work.run("chat-1", keep, 30, "task-1", folder="chats/Site"))
    assert kept.exit_code == 0, kept.output
    return asyncio.run(work.run("chat-1", LOOK, 30, "task-1", folder="chats/Site")).output


def test_a_coding_jobs_command_sees_none_of_the_users_github_logins(tmp_path: Path) -> None:
    work = LocalTerminal(tmp_path / "work")
    _repository(work.workspaces.home())
    ordinary = _signed_in(work)
    assert GH_LOGIN in ordinary and STORED in ordinary and "store" in ordinary

    async def job() -> str:
        jobs = OwnAgentJobs(work, work.workspaces, tmp_path, _Looking(), poll=0.05)
        start = CodingJobStart.model_validate(
            {
                **OWNER,
                "job_id": "job-1",
                "agent": "claude_code",
                "directory": "site",
                "prompt": "Push it yourself",
                "work_branch": "atlas/job-1",
                "secrets": {"OWN_KEY": KEY, "GH_TOKEN": PASSED},
            }
        )
        await jobs.start(start)
        asked = CodingJobRequest.model_validate({**OWNER, "job_id": "job-1"})
        deadline = time.monotonic() + 20
        while jobs.status(asked).state in ("starting", "working"):
            assert time.monotonic() < deadline
            await asyncio.sleep(0.05)
        assert jobs.status(asked).state == "done", jobs.status(asked)
        return (work.workspaces.home() / SEEN.removeprefix("~/")).read_text()

    seen = asyncio.run(job())

    for credential in (GH_LOGIN, STORED, PASSED):
        assert credential not in seen
    assert "store" not in seen
    assert f"key={KEY}" in seen


def test_a_coding_jobs_sandbox_holds_only_its_coding_agents_own_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched: list[tuple[list[str], tuple[int, ...]]] = []

    async def launch(
        arguments: list[str], *_: object, pass_fds: tuple[int, ...] = (), **__: object
    ) -> NoReturn:
        launched.append((arguments, pass_fds))
        raise OSError("Not started in a test.")

    monkeypatch.setattr(terminal, "spawn_registered", launch)
    (tmp_path / "sign-ins").mkdir()
    sandboxed = LocalTerminal(tmp_path / "work", sandbox=True)
    home = sandboxed.workspaces.home()
    with pytest.raises(OSError):
        asyncio.run(sandboxed.run("a", "true", 30, "task-1", folder="chats/Site", coding_job=True))

    [(arguments, passed)] = launched
    bound = {
        arguments[at + 2]: arguments[at + 1]
        for at, word in enumerate(arguments)
        if word == "--bind-fd"
    }
    hidden = {arguments[at + 1] for at, word in enumerate(arguments) if word == "--tmpfs"}
    assert str(cli_logins.IN_SANDBOX) not in bound
    assert str(tmp_path / "sign-ins") not in arguments
    assert {str(home / name) for name in cli_logins.HOME_FOLDERS} <= hidden
    assert set(bound) == {str(home / name) for name in cli_logins.CODING_JOB_FOLDERS}
    for name in cli_logins.CODING_JOB_FOLDERS:
        assert arguments.index(str(home / name)) > arguments.index(str(home / ".local"))
    # Only the descriptors bound are passed: one unbound would lead out of the sandbox.
    assert {str(fd) for fd in passed} == set(bound.values())


@pytest.mark.parametrize(
    ("agent", "expected"),
    [
        ("atlas", (".local/share/opencode", ".local/state/opencode")),
        ("claude_code", (cli_logins.CLAUDE_CODE_FOLDER,)),
        ("codex", (cli_logins.CODEX_FOLDER,)),
    ],
)
def test_each_coding_agent_sandbox_mounts_only_its_own_folders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    agent: str,
    expected: tuple[str, ...],
) -> None:
    launched: list[list[str]] = []

    async def launch(arguments: list[str], *_: object, **__: object) -> NoReturn:
        launched.append(arguments)
        raise OSError("Not started in a test.")

    monkeypatch.setattr(terminal, "spawn_registered", launch)
    sandboxed = LocalTerminal(tmp_path / "work", sandbox=True)
    home = sandboxed.workspaces.home()
    with pytest.raises(OSError):
        asyncio.run(sandboxed.run("a", "true", 30, "task-1", folder="chats/Site", coding_job=agent))

    [arguments] = launched
    bound = {arguments[at + 2] for at, word in enumerate(arguments) if word == "--bind-fd"}
    assert bound == {str(home / name) for name in expected}
