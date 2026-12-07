"""The install commands Set it up shows for Atlas on another computer, run as a person or a script
runs them there: a download that fails or doesn't match its pinned SHA-256 runs nothing, leaves
no download behind and ends with a failing status, so `&&` after it and a script calling it stop
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import functools
import hashlib
import http.server
import io
import os
import shutil
import subprocess
import sys
import tarfile
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from atlas.harness import codex_program, plan_installs
from atlas.store.model_keys import SubscriptionName

# Stands in for each vendor's build or installer: it puts a program where the real one would.
INSTALLER = b'#!/bin/sh\nmkdir -p "$HOME/.local/bin" && echo "$@" > "$HOME/.local/bin/installed"\n'
WINDOWS_TARGET = "x86_64-pc-windows-msvc.exe"
ON_A_PC = sys.platform == "win32"
SHELLS = [shell for shell in ("bash", "sh", "zsh") if shutil.which(shell)]
posix = pytest.mark.skipif(ON_A_PC, reason="a Mac's or Linux's command runs in a POSIX shell")
# A PC's command is pasted into Windows PowerShell 5.1 or PowerShell 7; elsewhere only 7 runs.
POWERSHELLS = [
    shell for shell in (("powershell", "pwsh") if ON_A_PC else ("pwsh",)) if shutil.which(shell)
]


class Computer:
    """The other computer: its own home and temp folder, and a folder its downloads come from."""

    def __init__(self, root: Path) -> None:
        self.home = root / "home"
        self.temp = root / "temp"
        self.served = root / "served"
        for folder in (self.home, self.temp, self.served):
            folder.mkdir()

    def serve(self, name: str, content: bytes) -> str:
        (self.served / name).write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def run(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        # A PowerShell window opened on its own finds its own modules; PowerShell 7's PSModulePath
        # left in place hides Get-FileHash from Windows PowerShell 5.1.
        env = {
            **{k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "TMPDIR": str(self.temp),
            "TEMP": str(self.temp),
            "TMP": str(self.temp),
            "XDG_CACHE_HOME": str(self.home.parent / "cache"),
        }
        return subprocess.run(argv, env=env, capture_output=True, text=True, check=False)

    def installed(self) -> list[str]:
        """The files in its home, leaving out AppData, where PowerShell keeps its own cache."""
        return sorted(
            path
            for path in (
                p.relative_to(self.home).as_posix() for p in self.home.rglob("*") if p.is_file()
            )
            if not path.startswith("AppData/")
        )

    def left_in_temp(self) -> list[Path]:
        return list(self.temp.iterdir())


@pytest.fixture
def other(tmp_path: Path) -> Computer:
    return Computer(tmp_path)


def _posix(name: SubscriptionName, on: str, served: Path) -> str:
    """The shown command, its download fetched from `served` instead of the vendor."""
    command = plan_installs.install(name, on)
    for vendor in (
        f"https://downloads.claude.ai/claude-code-releases/{plan_installs.CLAUDE_VERSION}/{on}",
        "https://claude.ai",
        "https://chatgpt.com/codex",
    ):
        command = command.replace(vendor, served.as_uri())
    assert served.as_uri() in command, command
    return command


@posix
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("on", ["linux-x64", "darwin-arm64"])
def test_claude_code_installs_from_a_download_that_matches_its_sum(
    other: Computer, shell: str, on: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(plan_installs.CLAUDE_SUMS, on, other.serve("claude", INSTALLER))

    ran = other.run([shell, "-c", _posix("claude", on, other.served)])

    assert ran.returncode == 0, ran.stderr
    assert (other.home / ".local/bin/installed").read_text() == "install 2.1.332\n"
    assert other.left_in_temp() == []


@posix
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("on", ["linux-x64", "darwin-arm64"])
def test_a_claude_code_download_that_fails_its_sum_runs_nothing_and_fails(
    other: Computer, shell: str, on: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    other.serve("claude", INSTALLER)
    monkeypatch.setitem(
        plan_installs.CLAUDE_SUMS, on, hashlib.sha256(b"the real build").hexdigest()
    )
    command = _posix("claude", on, other.served)

    ran = other.run([shell, "-c", f"{command} && touch $HOME/after"])

    assert ran.returncode != 0
    assert "FAILED" in ran.stdout + ran.stderr
    assert other.installed() == [], "nothing of the download ran, and `&&` went no further"
    assert other.left_in_temp() == []


@posix
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    ("name", "on"), [("claude", "linux-x64"), ("chatgpt", "linux-x64"), ("claude", "freebsd-x64")]
)
def test_a_failed_download_fails_the_command(
    other: Computer, shell: str, name: SubscriptionName, on: str
) -> None:
    ran = other.run([shell, "-c", _posix(name, on, other.served)])

    assert ran.returncode != 0
    assert other.installed() == []
    assert other.left_in_temp() == []


@posix
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    ("name", "on", "args"),
    [
        ("chatgpt", "linux-x64", f"--release {codex_program.KNOWN_GOOD}"),
        ("claude", "freebsd-x64", plan_installs.CLAUDE_VERSION),
    ],
)
def test_a_vendors_installer_runs_at_the_pinned_version_and_its_failure_fails_the_command(
    other: Computer, shell: str, name: SubscriptionName, on: str, args: str
) -> None:
    other.serve("install.sh", INSTALLER)
    command = _posix(name, on, other.served)

    ran = other.run([shell, "-c", command])

    assert ran.returncode == 0, ran.stderr
    assert (other.home / ".local/bin/installed").read_text() == f"{args}\n"
    assert other.left_in_temp() == []

    other.serve("install.sh", b"echo 'checksum did not match' >&2; exit 3\n")
    assert other.run([shell, "-c", command]).returncode == 3
    assert other.left_in_temp() == []


@pytest.fixture
def web(other: Computer) -> Iterator[str]:
    """`other.served` over HTTP, as PowerShell's Invoke-WebRequest fetches it."""

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(other.served))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    thread.join()


def _codex_for_windows() -> bytes:
    """Codex's Windows release archive: one program named for its target."""
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        entry = tarfile.TarInfo(f"codex-{WINDOWS_TARGET}")
        entry.size = len(INSTALLER)
        tar.addfile(entry, io.BytesIO(INSTALLER))
    return archive.getvalue()


def _windows(name: SubscriptionName, download: str) -> str:
    """A PC's shown command, its download fetched from `download` instead of the vendor."""
    command = plan_installs.install(name, "win32-x64")
    vendor = (
        f"https://downloads.claude.ai/claude-code-releases/{plan_installs.CLAUDE_VERSION}"
        "/win32-x64/claude.exe"
        if name == "claude"
        else "https://github.com/openai/codex/releases/download/"
        f"rust-v{codex_program.KNOWN_GOOD}/codex-{WINDOWS_TARGET}.tar.gz"
    )
    assert vendor in command, command
    return command.replace(vendor, download)


def _powershell(shell: str, command: str) -> list[str]:
    return [shell, "-NoProfile", "-NonInteractive", "-Command", command]


needs_powershell = pytest.mark.skipif(not POWERSHELLS, reason="needs PowerShell 7 (pwsh)")
each_powershell = pytest.mark.parametrize("shell", POWERSHELLS)


@needs_powershell
@each_powershell
def test_a_pcs_codex_installs_from_a_download_that_matches_its_sum(
    other: Computer, web: str, shell: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sha256 = other.serve("codex.tar.gz", _codex_for_windows())
    monkeypatch.setitem(plan_installs.CODEX_WINDOWS_SUMS, "win32-x64", sha256)

    ran = other.run(_powershell(shell, _windows("chatgpt", f"{web}/codex.tar.gz")))

    assert ran.returncode == 0, ran.stderr
    assert other.installed() == [".local/bin/codex.exe"]
    assert other.left_in_temp() == []


@needs_powershell
@each_powershell
@pytest.mark.parametrize("name", ["claude", "chatgpt"])
def test_a_pcs_download_that_fails_its_sum_runs_nothing_and_fails(
    other: Computer, web: str, shell: str, name: SubscriptionName
) -> None:
    other.serve("download", _codex_for_windows())
    command = f"{_windows(name, f'{web}/download')}; New-Item $HOME/after"

    ran = other.run(_powershell(shell, command))

    assert ran.returncode != 0
    assert "did not match its pinned SHA-256" in ran.stderr + ran.stdout
    assert other.installed() == [], "nothing of the download ran, and the next line didn't run"
    assert other.left_in_temp() == []


@needs_powershell
@each_powershell
@pytest.mark.parametrize("name", ["claude", "chatgpt"])
def test_a_pcs_failed_download_fails_the_command(
    other: Computer, web: str, shell: str, name: SubscriptionName
) -> None:
    ran = other.run(_powershell(shell, _windows(name, f"{web}/missing")))

    assert ran.returncode != 0
    assert other.installed() == []
    assert other.left_in_temp() == []


@pytest.mark.skipif(not ON_A_PC, reason="Claude Code's Windows build runs only on a PC")
@each_powershell
def test_a_pcs_claude_code_fails_the_command_when_its_own_install_fails(
    other: Computer, web: str, shell: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PowerShell lets a program's failing exit code pass without stopping, so the command turns
    it into an error. findstr stands in for Claude Code's build: `findstr install 2.1.332` finds
    no file named 2.1.332 and exits 1."""
    findstr = Path(os.environ["SYSTEMROOT"]) / "System32" / "findstr.exe"
    sha256 = other.serve("claude.exe", findstr.read_bytes())
    monkeypatch.setitem(plan_installs.CLAUDE_SUMS, "win32-x64", sha256)
    command = f"{_windows('claude', f'{web}/claude.exe')}; New-Item $HOME/after"

    ran = other.run(_powershell(shell, command))

    assert ran.returncode != 0
    assert "Claude Code's install exited with 1." in ran.stderr + ran.stdout, ran.stderr
    assert other.installed() == [], "the next line didn't run"
    assert other.left_in_temp() == []
