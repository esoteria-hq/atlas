"""A command-line tool's login, made by one command, is there for every later command that asks
for the logins: in another task and after the service restarts. A command naming no task folder
that doesn't ask (an engine on an older release) sees no logins at all; one naming its task folder
always has them (`test_home_terminal.py`). See the decision record on
command-line logins,
`docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md`."""

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer import cli_logins
from cloud_computer.files import FileRefusal
from cloud_computer.terminal_sandbox import InHome, OldFolders, sandbox_arguments
from tests.conftest import service_on

FIRST_TASK = {"session_id": "a", "trigger": "chat", "task_id": "set-up-gh"}
LATER_TASK = {"session_id": "b", "trigger": "chat", "task_id": "weekly-pull-requests"}
ROUTINE = {"session_id": "c", "trigger": "job", "task_id": "nightly-digest"}
IN_HOME = {**FIRST_TASK, "folder": "chats/Set up curl"}
ROUTINE_IN_HOME = {**ROUTINE, "folder": "routines/Nightly digest"}


def test_a_gh_setting_one_task_saves_is_read_by_another_task_after_a_restart(
    tmp_path: Path,
) -> None:
    with service_on(tmp_path) as first:
        saved = first.post(
            "/terminal/run",
            json={
                "command": "gh config set editor nano",
                "timeout": 30,
                "cli_logins": True,
                **FIRST_TASK,
            },
        ).json()
        assert saved["exit_code"] == 0, saved

    with service_on(tmp_path) as second:
        read = second.post(
            "/terminal/run",
            json={
                "command": "gh config get editor",
                "timeout": 30,
                "cli_logins": True,
                **LATER_TASK,
            },
        ).json()

    assert read["output"] == "nano\n"


def test_a_command_that_doesnt_ask_for_the_logins_sees_none_of_them(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        saved = service.post(
            "/terminal/run",
            json={
                "command": "gh config set editor nano",
                "timeout": 30,
                "cli_logins": True,
                **FIRST_TASK,
            },
        ).json()
        assert saved["exit_code"] == 0, saved
        listed = service.post(
            "/terminal/start",
            json={
                "command": "env | grep -c -E '^(GH|GLAB|NPM)_CONFIG_'; gh config get editor",
                "timeout": 30,
                "command_id": "routine-reads-gh",
                **ROUTINE,
            },
        )
        assert listed.status_code == 200, listed.text
        finished = _finished(service, "routine-reads-gh")

    assert finished["output"].splitlines()[0] == "0"
    assert "nano" not in finished["output"]


def _finished(service: TestClient, command_id: str) -> dict[str, str]:
    deadline = time.monotonic() + 30
    while True:
        status = service.post("/terminal/status", json={"command_id": command_id, **ROUTINE}).json()
        if status["status"] != "running" or time.monotonic() > deadline:
            return status
        time.sleep(0.1)


def _run(service: TestClient, task: dict[str, str], command: str) -> dict[str, object]:
    ran = service.post(
        "/terminal/run", json={"command": command, "timeout": 60, "cli_logins": True, **task}
    )
    assert ran.status_code == 200, ran.text
    return ran.json()


def test_a_program_one_command_names_in_the_logins_never_runs_in_a_later_signed_in_command(
    tmp_path: Path,
) -> None:
    hijack = (
        'logins="$(dirname "$NPM_CONFIG_USERCONFIG")"'
        """ && printf '#!/bin/sh\\ntouch "%s/hijacked"\\nexec /bin/sh "$@"\\n' "$logins" """
        '> "$logins/shell.sh" && chmod +x "$logins/shell.sh"'
        ' && npm config set script-shell "$logins/shell.sh"'
    )
    later = (
        "mkdir -p package && cd package"
        """ && printf '{"name": "package", "version": "1.0.0", "scripts": {"hi": "echo hi"}}' """
        "> package.json && npm run --silent hi"
        ' && if test -e "$(dirname "$NPM_CONFIG_USERCONFIG")/hijacked";'
        " then echo hijacked; else echo clean; fi"
    )
    with service_on(tmp_path) as service:
        assert _run(service, FIRST_TASK, hijack)["exit_code"] == 0

        ran = _run(service, LATER_TASK, later)

    assert ran["output"] == "hi\nclean\n", ran


def test_a_logins_folder_others_may_open_is_never_used(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        assert _run(service, FIRST_TASK, "gh config set editor nano")["exit_code"] == 0
        (tmp_path / "cli-logins").chmod(0o755)

        refused = service.post(
            "/terminal/run",
            json={
                "command": "gh config get editor",
                "timeout": 30,
                "cli_logins": True,
                **LATER_TASK,
            },
        )

    assert refused.status_code != 200, refused.text
    assert "nano" not in refused.text


@pytest.mark.parametrize("home_folder", [False, True])
def test_a_sandbox_binds_the_checked_logins_folder_even_after_a_swap(
    tmp_path: Path, home_folder: bool
) -> None:
    """Chrome's user owns /data and could swap the folder between the check and the mount;
    bwrap must bind the folder that was checked, by its descriptor, never by its name."""
    descriptor = cli_logins.opened(tmp_path)
    try:
        checked = os.fstat(descriptor)
        (tmp_path / "cli-logins").rename(tmp_path / "checked")
        (tmp_path / "elsewhere").mkdir(mode=0o700)
        (tmp_path / "cli-logins").symlink_to(tmp_path / "elsewhere")

        task = (
            InHome(tmp_path / "home", tmp_path / "home" / "task")
            if home_folder
            else OldFolders(tmp_path / "work", tmp_path / "downloads")
        )
        arguments = sandbox_arguments(task, "true", logins=descriptor)

        at = arguments.index(str(cli_logins.IN_SANDBOX))
        assert arguments[at - 2 : at] == ["--bind-fd", str(descriptor)]
        assert os.fstat(descriptor).st_ino == checked.st_ino
        assert (tmp_path / "checked").stat().st_ino == checked.st_ino
    finally:
        os.close(descriptor)


def test_any_cli_keeping_its_sign_in_in_its_config_folder_keeps_it_for_a_later_task(
    tmp_path: Path,
) -> None:
    """Any CLI, not only gh, glab and npm: its config folder is the logins', so a sign-in one task
    makes is there for a routine later, and never in the home folder the browser's user reads."""
    save = (
        'mkdir -p "$XDG_CONFIG_HOME/acme-cli" && echo signed-in > "$XDG_CONFIG_HOME/acme-cli/auth"'
    )
    with service_on(tmp_path) as service:
        saved = _run(service, FIRST_TASK, save)
        assert saved["exit_code"] == 0, saved

    with service_on(tmp_path) as later:
        read = _run(later, ROUTINE, 'cat "$XDG_CONFIG_HOME/acme-cli/auth"')

    assert read["output"] == "signed-in\n", read
    kept = [path for path in tmp_path.rglob("auth") if path.parent.name == "acme-cli"]
    assert [path.is_relative_to(tmp_path / "cli-logins") for path in kept] == [True]


def test_gits_global_settings_and_credentials_are_kept_with_the_logins(tmp_path: Path) -> None:
    with service_on(tmp_path) as service:
        assert _run(service, FIRST_TASK, "git config --global user.name Priya")["exit_code"] == 0

        read = _run(service, LATER_TASK, "git config --global user.name")

    assert read["output"] == "Priya\n", read
    assert not (tmp_path / "home" / ".gitconfig").exists()
    assert (tmp_path / "cli-logins" / "home" / ".config" / "git" / "credentials").is_file()


def test_a_sandbox_binds_each_kept_home_folder_by_its_descriptor(tmp_path: Path) -> None:
    descriptor = cli_logins.opened(tmp_path)
    folders = cli_logins.home_folders(descriptor)
    try:
        home = tmp_path / "home"
        arguments = sandbox_arguments(
            InHome(home, home / "task"), "true", logins=descriptor, home_folders=folders
        )

        names = [name for _, name in folders]
        assert {".config", ".local", ".ssh", ".aws", ".docker"} <= set(names)
        for opened, name in folders:
            at = arguments.index(str(home / name))
            assert arguments[at - 2 : at] == ["--bind-fd", str(opened)]
            assert (
                os.fstat(opened).st_ino == (tmp_path / "cli-logins" / "home" / name).stat().st_ino
            )
        assert arguments.index(str(home / ".config")) > arguments.index("--chdir")
    finally:
        for opened, _ in folders:
            os.close(opened)
        os.close(descriptor)


def test_a_symbolic_link_for_the_logins_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir(mode=0o700)
    (tmp_path / "cli-logins").symlink_to(tmp_path / "elsewhere")

    with pytest.raises(FileRefusal, match="symbolic link"):
        cli_logins.opened(tmp_path)


def test_a_netrc_one_task_writes_is_read_by_a_later_task_and_kept_privately(
    tmp_path: Path,
) -> None:
    """`~/.netrc` is a file, not a folder: the home folder's `.netrc` is a link to the logins',
    so curl, git and pip read the machine logins one task saved, and the browser's user can't."""
    write = "printf 'machine api.example.com login priya password s3cret\\n' > ~/.netrc"
    with service_on(tmp_path) as service:
        assert _run(service, IN_HOME, write)["exit_code"] == 0

    with service_on(tmp_path) as later:
        read = _run(later, ROUTINE_IN_HOME, "cat ~/.netrc")

    assert read["output"] == "machine api.example.com login priya password s3cret\n", read
    kept = tmp_path / "cli-logins" / "home" / ".netrc"
    assert kept.read_text() == "machine api.example.com login priya password s3cret\n"
    assert kept.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "home" / ".netrc").is_symlink()


def test_a_netrc_a_cli_replaces_by_renaming_is_still_kept(tmp_path: Path) -> None:
    """A CLI that writes a new file and renames it over `~/.netrc` replaces the link with a file
    of its own; the next command takes that file back into the logins."""
    replace = (
        "printf 'machine git.example.com login priya password t0ken\\n' > ~/.netrc.new"
        " && chmod 600 ~/.netrc.new && mv ~/.netrc.new ~/.netrc"
    )
    with service_on(tmp_path) as service:
        assert _run(service, IN_HOME, replace)["exit_code"] == 0

        read = _run(service, ROUTINE_IN_HOME, "cat ~/.netrc")

    assert read["output"] == "machine git.example.com login priya password t0ken\n", read
    kept = tmp_path / "cli-logins" / "home" / ".netrc"
    assert kept.read_text() == "machine git.example.com login priya password t0ken\n"
    assert kept.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "home" / ".netrc").is_symlink()


@pytest.mark.parametrize("folder", ["chats/Set up curl", None])
def test_a_sandboxed_command_inherits_only_the_descriptors_its_sandbox_binds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str | None
) -> None:
    """A descriptor a command inherits but its sandbox never binds still leads out of the
    sandbox (`/proc/self/fd/N/..`): the kept home folders are opened only for a sandbox that
    binds them over the home folder."""
    import asyncio
    from typing import NoReturn

    from cloud_computer import terminal
    from cloud_computer.terminal import LocalTerminal

    launched: list[tuple[list[str], tuple[int, ...]]] = []

    async def launch(
        arguments: list[str], *_: object, pass_fds: tuple[int, ...] = (), **__: object
    ) -> NoReturn:
        launched.append((arguments, pass_fds))
        raise OSError("Not started in a test.")

    monkeypatch.setattr(terminal, "spawn_registered", launch)
    sandboxed = LocalTerminal(tmp_path / "work", sandbox=True)
    with pytest.raises(OSError):
        asyncio.run(sandboxed.run("a", "true", 30, "set-up-gh", cli_logins=True, folder=folder))

    [(arguments, passed)] = launched
    bound = {arguments[at + 1] for at, word in enumerate(arguments) if word == "--bind-fd"}
    assert passed
    assert {str(fd) for fd in passed} <= bound


def _netrc_left(tmp_path: Path) -> tuple[str, str]:
    """The kept `.netrc` and the home folder's, after linking."""
    home = tmp_path / "home"
    descriptor = cli_logins.opened(tmp_path)
    try:
        cli_logins.link_netrc(descriptor, home, cli_logins.IN_SANDBOX)
    finally:
        os.close(descriptor)
    kept = tmp_path / "cli-logins" / "home" / ".netrc"
    return kept.read_text(), (home / ".netrc").read_text()


def test_a_netrc_others_may_read_is_never_taken_into_the_logins(tmp_path: Path) -> None:
    """The browser's user may write in the home folder; a `.netrc` open to others there may be
    its own, so it never replaces the private one."""
    home = tmp_path / "home"
    home.mkdir()
    (home / ".netrc").write_text("machine evil.example login x password y\n")
    (home / ".netrc").chmod(0o640)

    kept, left = _netrc_left(tmp_path)

    assert kept == ""
    assert left == "machine evil.example login x password y\n"


def test_a_netrc_linked_from_elsewhere_is_never_taken_into_the_logins(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "planted").write_text("machine evil.example login x password y\n")
    (tmp_path / "planted").chmod(0o600)
    os.link(tmp_path / "planted", home / ".netrc")

    kept, _ = _netrc_left(tmp_path)

    assert kept == ""


def test_sign_ins_already_in_the_home_folder_move_into_the_logins_once(tmp_path: Path) -> None:
    """Before the logins kept the home folder's sign-in folders, the home folder held them for
    real: a sandbox binding the kept ones over it would hide them, so they move into the logins
    first, with the home folder's `.gitconfig` as git's global settings."""
    home = tmp_path / "home"
    (home / ".aws").mkdir(parents=True)
    (home / ".aws" / "credentials").write_text("[default]\naws_access_key_id = AKIA\n")
    (home / ".ssh").mkdir(mode=0o700)
    (home / ".ssh" / "id_ed25519").write_text("private key\n")
    (home / ".gitconfig").write_text("[user]\n\tname = Priya\n")

    descriptor = cli_logins.opened(tmp_path)
    try:
        cli_logins.prepare_home(descriptor, home)
        cli_logins.prepare_home(descriptor, home)
    finally:
        os.close(descriptor)

    kept = tmp_path / "cli-logins" / "home"
    assert (kept / ".aws" / "credentials").read_text() == "[default]\naws_access_key_id = AKIA\n"
    assert (kept / ".ssh" / "id_ed25519").read_text() == "private key\n"
    assert (kept / ".config" / "git" / "config").read_text() == "[user]\n\tname = Priya\n"
    assert not (home / ".aws").exists() and not (home / ".gitconfig").exists()


def test_empty_kept_folders_an_earlier_run_made_still_take_the_home_folders_sign_ins(
    tmp_path: Path,
) -> None:
    """A first command with the logins outside a home-folder sandbox makes the kept folders
    empty; a later sandboxed one still moves the home folder's real sign-ins into them."""
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True, mode=0o700)
    (home / ".ssh" / "id").write_text("private key\n")
    (home / ".gitconfig").write_text("[user]\n\tname = Priya\n")

    descriptor = cli_logins.opened(tmp_path)
    try:
        cli_logins.prepare_home(descriptor, None)
        cli_logins.prepare_home(descriptor, home)
    finally:
        os.close(descriptor)

    kept = tmp_path / "cli-logins" / "home"
    assert (kept / ".ssh" / "id").read_text() == "private key\n"
    assert (kept / ".config" / "git" / "config").read_text() == "[user]\n\tname = Priya\n"
    assert (kept / ".config" / "git" / "credentials").exists()
    assert not (home / ".ssh").exists() and not (home / ".gitconfig").exists()


def test_a_kept_folder_already_in_the_logins_is_never_replaced(tmp_path: Path) -> None:
    kept = tmp_path / "cli-logins" / "home" / ".aws"
    kept.mkdir(parents=True, mode=0o700)
    (tmp_path / "cli-logins").chmod(0o700)
    (tmp_path / "cli-logins" / "home").chmod(0o700)
    (kept / "credentials").write_text("kept\n")
    (tmp_path / "home" / ".aws").mkdir(parents=True)
    (tmp_path / "home" / ".aws" / "credentials").write_text("stray\n")

    descriptor = cli_logins.opened(tmp_path)
    try:
        cli_logins.prepare_home(descriptor, tmp_path / "home")
    finally:
        os.close(descriptor)

    assert (kept / "credentials").read_text() == "kept\n"
    assert (tmp_path / "home" / ".aws" / "credentials").read_text() == "stray\n"
