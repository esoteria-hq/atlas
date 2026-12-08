"""The terminal's sandbox: the clean environment a command starts with, and the bubblewrap command
line that shows it the home folder, the user's logins and, for a native app, its task's display
(docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md)."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

from cloud_computer import cli_logins
from cloud_computer.files import FileRefusal
from cloud_computer.workspaces import Workspaces

# Where a native app keeps its own settings (LibreOffice's profile), never in the home folder.
APP_FILES = Path("/run/apps")


@dataclass(frozen=True)
class InHome:
    """A task naming its task folder: the whole home folder, writable, starting in `start`."""

    folder: Path
    start: Path

    def home(self, *, sandboxed: bool) -> Path:
        """`HOME`: the home folder, at the same path in the sandbox as outside it."""
        return self.folder

    def binds(self) -> list[str]:
        return ["--bind", str(self.folder), str(self.folder), "--chdir", str(self.start)]


@dataclass(frozen=True)
class OldFolders:
    """A task naming no task folder (an engine on an older release): its old work folder and its
    downloads, as `/work` and `/downloads`."""

    work: Path
    downloads: Path

    def home(self, *, sandboxed: bool) -> Path:
        """`HOME`: the work folder, `/work` in the sandbox."""
        return Path("/work") if sandboxed else self.work

    def binds(self) -> list[str]:
        return [
            "--bind",
            str(self.work),
            "/work",
            "--bind",
            str(self.downloads),
            "/downloads",
            "--chdir",
            "/work",
        ]


def clean_environment(work: Path) -> dict[str, str]:
    """A clean environment: none of the service's own, but the proxy that is the terminal's only
    way out to the internet on the cloud computer (package downloads)."""
    kept = {
        name: value
        for name, value in os.environ.items()
        if name.lower() in ("http_proxy", "https_proxy", "no_proxy", "pip_index_url")
    }
    for name, value in kept.items():
        if name.lower() == "no_proxy":
            continue
        try:
            address = urlsplit(value if "://" in value else "//" + value)
            credential_query = any(
                key.lower()
                in {"key", "api_key", "apikey", "token", "access_token", "password", "secret"}
                for key, _ in parse_qsl(address.query)
            )
            credential = (
                address.username is not None or address.password is not None or credential_query
            )
        except ValueError:
            credential = True
        if credential:
            raise FileRefusal(
                "Authenticated proxy or package-index credentials cannot enter helper "
                "environments. Configure authentication in a trusted transport."
            )
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin",
        "HOME": str(work),
        "LANG": "C.UTF-8",
        **kept,
    }


@dataclass(frozen=True)
class SeenLogins:
    """What of the user's logins a command sees: the logins folder bound at
    `cli_logins.IN_SANDBOX` (`bound`), the kept folders bound over the home folder (`folders`),
    the home folders made empty for it (`hidden`), and the variables that send programs to them
    (`environment`). Its descriptors are the caller's to close."""

    bound: int | None = None
    folders: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])
    hidden: tuple[str, ...] = ()
    environment: dict[str, str] = field(default_factory=dict[str, str])

    def descriptors(self) -> tuple[int, ...]:
        return (*(() if self.bound is None else (self.bound,)), *(fd for fd, _ in self.folders))


def seen_logins(
    data: Path,
    seen: InHome | OldFolders,
    *,
    sandboxed: bool,
    coding_job: cli_logins.CodingJobScope = False,
) -> SeenLogins:
    """The user's logins as a signed-in command `seen` there sees them. A coding job's command
    sees only its coding agent's own folders and no global git settings, so nothing lets it push."""
    if coding_job:
        return _coding_job_logins(data, seen, sandboxed=sandboxed, coding_job=coding_job)
    logins = cli_logins.opened(data)
    folders: list[tuple[int, str]] = []
    try:
        bound_over = _home_bound_over(seen, sandboxed=sandboxed)
        cli_logins.prepare_home(logins, bound_over)
        if bound_over is not None:
            folders = cli_logins.home_folders(logins)
        if isinstance(seen, InHome):
            at = cli_logins.IN_SANDBOX if sandboxed else cli_logins.folder(data)
            cli_logins.link_netrc(logins, seen.folder, at)
    except BaseException:
        for opened in (logins, *(fd for fd, _ in folders)):
            os.close(opened)
        raise
    kept_home = (
        cli_logins.folder(data) / cli_logins.HOME
        if not sandboxed
        else seen.folder
        if isinstance(seen, InHome)
        else None
    )
    environment = cli_logins.environment(
        cli_logins.folder(data), sandboxed=sandboxed, home=kept_home
    )
    return SeenLogins(logins, folders, (), environment)


def _coding_job_logins(
    data: Path,
    seen: InHome | OldFolders,
    *,
    sandboxed: bool,
    coding_job: cli_logins.CodingJobScope = True,
) -> SeenLogins:
    environment = {"GIT_CONFIG_GLOBAL": os.devnull}
    if (bound_over := _home_bound_over(seen, sandboxed=sandboxed)) is None:
        return SeenLogins(environment=environment)
    logins = cli_logins.opened(data)
    try:
        cli_logins.prepare_home(logins, bound_over)
        if isinstance(coding_job, dict) and coding_job.get("agent") == "acp":
            harness_id = str(coding_job.get("id") or "")
            raw_dirs = coding_job.get("state_dirs")
            state_dirs = (
                [str(each) for each in cast(list[Any], raw_dirs)]
                if isinstance(raw_dirs, list)
                else []
            )
            folders = cli_logins.acp_harness_folders(logins, harness_id, state_dirs)
        else:
            agent = coding_job if isinstance(coding_job, str) else None
            folders = cli_logins.coding_job_folders(logins, agent=agent)
    finally:
        os.close(logins)
    return SeenLogins(folders=folders, hidden=cli_logins.HOME_FOLDERS, environment=environment)


def _home_bound_over(seen: InHome | OldFolders, *, sandboxed: bool) -> Path | None:
    """The home folder a sandbox binds the kept home folders over, which alone may move the home
    folder's own into them: a command run unsandboxed reaches past any binding."""
    return seen.folder if sandboxed and isinstance(seen, InHome) else None


def sandbox_arguments(
    task: InHome | OldFolders,
    command: str,
    logins: int | None = None,
    home_folders: list[tuple[int, str]] | tuple[()] = (),
    hidden: tuple[str, ...] = (),
) -> list[str]:
    """Expose the task's files (`task`) and the CLI logins only; the UID firewall restricts
    networking. `logins` and each of `home_folders` are descriptors bwrap binds."""
    arguments = [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--new-session",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/etc",
        "--dir",
        "/run",
        *task.binds(),
    ]
    for name in (
        "/usr",
        "/bin",
        "/lib",
        "/lib64",
        "/opt/cloud-computer",
        "/etc/ssl",
        "/etc/resolv.conf",
        "/etc/hosts",
        # Distro numerical libraries resolve through these public, read-only package links.
        "/etc/alternatives",
        "/etc/matplotlibrc",
        # Debian's LibreOffice registry and the fonts it draws pages with live outside /usr.
        "/etc/libreoffice",
        "/etc/fonts",
    ):
        if Path(name).exists():
            arguments.extend(["--ro-bind", name, name])
    if logins is not None:
        # bwrap checks the mount is the descriptor's folder, then closes it, so ".." leads nowhere.
        arguments.extend(["--bind-fd", str(logins), str(cli_logins.IN_SANDBOX)])
    if isinstance(task, InHome):
        for name in hidden:
            arguments.extend(["--tmpfs", str(task.folder / name)])
        for descriptor, name in home_folders:
            arguments.extend(["--bind-fd", str(descriptor), str(task.folder / name)])
    return [*arguments, "/bin/bash", "-c", command]


def app_arguments(
    arguments: list[str],
    workspaces: Workspaces,
    task_id: str | None,
    display: int,
    apps: Path | None = None,
) -> tuple[list[str], int]:
    """A native app's command line: its task's display and session bus, and, given `apps`, the
    task's own folder for the apps' settings, writable at `APP_FILES`."""
    if task_id is None:
        raise FileRefusal("Native apps must belong to a task.")
    owned = workspaces.task_root(task_id) / "display"
    authority = owned / "Xauthority"
    if not authority.is_file():
        raise FileRefusal("This task has no owned display.")
    descriptor = os.open(authority, os.O_RDONLY | os.O_NOFOLLOW)
    bus = owned / "bus.sock"
    kept = ["--bind", str(apps), str(APP_FILES)] if apps is not None else []
    return [
        *arguments[:-3],
        *kept,
        "--bind",
        str(bus),
        "/run/session-bus",
        "--setenv",
        "DBUS_SESSION_BUS_ADDRESS",
        "unix:path=/run/session-bus",
        "--setenv",
        "AT_SPI_BUS_ADDRESS",
        "unix:path=/run/session-bus",
        "--setenv",
        "GTK_MODULES",
        "gail:atk-bridge",
        "--setenv",
        "XDG_CONFIG_DIRS",
        "/opt/cloud-computer/infra/desktop/config",
        "--setenv",
        "SAL_USE_VCLPLUGIN",
        "gtk3",
        "--setenv",
        "SAL_ACCESSIBILITY_ENABLED",
        "1",
        "--ro-bind-data",
        str(descriptor),
        "/run/Xauthority",
        "--setenv",
        "DISPLAY",
        f":{display}",
        "--setenv",
        "XAUTHORITY",
        "/run/Xauthority",
        *arguments[-3:],
    ], descriptor
