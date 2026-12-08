"""The Windows installer's test computer (tests/scripts/test_install_ps1*.py): scripts/install.ps1
run by Windows PowerShell 5.1 as the app runs it (-File) or as a person pastes it (iex), in a home
of its own. uv, the engine (`atlas`), Atlas's Chrome's service, schtasks and Chrome are stand-ins
that record how they were run: one small program, compiled here, that runs the Python fake named
after it. Windows only."""

import contextlib
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ElementTree
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.waits import HANG_GUARD

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install.ps1"
PARTS = SCRIPT.parent / "install-windows"
CHROME_VERSION = "158.0.8127.88"
# install.ps1's steps, in the order it loads them.
STEPS = ["common", "system", "code", "profile", "tasks", "chrome", "app", "main"]
GIT_VERSION = "2.56.1"
TASK = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"

# Runs FAKES\<its own name>.py with the same arguments, under FAKE_PYTHON, and exits with its code.
STAND_IN = r"""
using System;
using System.Diagnostics;
using System.IO;
using System.Text;

static class StandIn {
  static string Quote(string a) {
    if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return a;
    var quoted = new StringBuilder("\"");
    int slashes = 0;
    foreach (char c in a) {
      if (c == '\\') { slashes++; continue; }
      quoted.Append('\\', c == '"' ? slashes * 2 + 1 : slashes);
      slashes = 0;
      quoted.Append(c);
    }
    quoted.Append('\\', slashes * 2).Append('"');
    return quoted.ToString();
  }

  static int Main(string[] args) {
    string self = Process.GetCurrentProcess().MainModule.FileName;
    string fake = Path.Combine(Environment.GetEnvironmentVariable("FAKES"),
      Path.GetFileNameWithoutExtension(self) + ".py");
    var line = new StringBuilder(Quote(fake));
    foreach (string a in args) line.Append(' ').Append(Quote(a));
    string python = Environment.GetEnvironmentVariable("FAKE_PYTHON");
    var info = new ProcessStartInfo(python, line.ToString());
    info.UseShellExecute = false;
    info.EnvironmentVariables["STANDIN_SELF"] = self;
    Process run = Process.Start(info);
    run.WaitForExit();
    return run.ExitCode;
  }
}
"""

_SAY = """import json, os, shutil, sys
from pathlib import Path
args = sys.argv[1:]
def say(line):
    with open(os.environ["LOG"], "a", encoding="utf-8") as log:
        log.write(line + "\\n")
"""

FAKES = {
    # `uv sync` makes the environment: the engine's `atlas`, its Python, the pythonw its tasks run
    # and the pyvenv.cfg naming the Python it runs on, or in cloud_computer\ the service's
    # `cloud-computer`.
    "uv": """
if os.environ.get("FAIL_UV"):
    sys.exit(1)
here = Path.cwd()
scripts = here / ".venv" / "Scripts"
scripts.mkdir(parents=True, exist_ok=True)
standin = os.environ["STANDIN"]
python = os.environ.get("UV_PYTHON", "of uv's choice")
say("uv " + args[0] + " in " + here.name + " with Python " + python)
if here.name == "cloud_computer":
    say("uv " + " ".join(args) + " in cloud_computer")
    shutil.copy(standin, scripts / "cloud-computer.exe")
else:
    registry = os.environ.get("UV_PYTHON_INSTALL_REGISTRY", "")
    say("uv " + " ".join(args) + " UV_PYTHON_INSTALL_REGISTRY=" + registry)
    home = Path(os.environ["UV_PYTHON_INSTALL_DIR"]) / "cpython-3.12.13-windows-x86_64-none"
    (here / ".venv" / "pyvenv.cfg").write_text("home = " + str(home) + "\\n")
    shutil.copy(standin, scripts / "atlas.exe")
    shutil.copy(standin, scripts / "pythonw.exe")
    shutil.copy(standin, scripts / "python.exe")
""",
    # The environment's Python is the tests' own, which reads the profile's database as the
    # installed one does.
    "python": """
import subprocess
sys.exit(subprocess.run([sys.executable, *args]).returncode)
""",
    "atlas": """
home = Path(os.environ["ATLAS_HOME"])
utf8 = os.environ.get("PYTHONUTF8", "")
say("atlas finds programs first in " + os.environ["PATH"].split(os.pathsep)[0])
say("atlas " + " ".join(args) + " ATLAS_HOME=" + str(home) + " PYTHONUTF8=" + utf8)
if args[:1] == ["model"] and os.environ.get("RUNS_ON"):
    print(os.environ["RUNS_ON"])
if args[:1] == ["setup"]:
    client = {"server_url": args[2], "token": "made-by-setup", "self_hosted": True}
    (home / "client.json").write_text(json.dumps(client))
    (home / "token.sha256").write_text("hash")
if args[:1] == ["connect"]:
    if os.environ.get("NO_CONNECT_CODE"):
        print("atlas connect: Atlas isn't set up on this computer yet", file=sys.stderr)
        sys.exit(1)
    print("The connect code of Atlas on this computer.\\n\\natlas1_secret-for-" + args[2])
if args[:2] == ["chrome", "off"] and os.environ.get("FAIL_CHROME_OFF"):
    sys.exit(1)
if args[:2] == ["chrome", "cant-start"]:
    said = dict(zip(args[2::2], args[3::2]))
    (home / "cant-start.json").write_text(json.dumps(said))
if args[:2] == ["chrome", "set-up"]:
    if os.environ.get("FAIL_CHROME_SET_UP"):
        sys.exit(1)
    (home / "credentials").mkdir(exist_ok=True)
    (home / "atlas-chrome").mkdir(exist_ok=True)
    key = home / "credentials" / "atlas-chrome.key"
    if not key.exists():
        key.write_text(os.urandom(16).hex())
    (home / "atlas-chrome" / "key.sha256").write_text("the hash of " + key.read_text())
    (home / "config.yaml").write_text("atlas_chrome: http://127.0.0.1:" + args[3] + "\\n")
""",
    # Task Scheduler: a task is its definition (TASKS\\<name>.xml) and its state (<name>.state).
    # A real task's program has exited once /End returns, so a stand-in server that listens while
    # its task runs (<name>.listening, _serve_chrome) has stopped listening before this returns.
    "schtasks": """
import time
say("schtasks " + " ".join(args))
tasks = Path(os.environ["TASKS"])
tasks.mkdir(exist_ok=True)
verb = args[0].lower()
name = args[args.index("/TN") + 1]
definition, state = tasks / (name + ".xml"), tasks / (name + ".state")
if verb == "/create":
    if os.environ.get("FAIL_TASKS"):
        sys.exit(1)
    shutil.copy(args[args.index("/XML") + 1], definition)
    state.write_text("ready")
    sys.exit(0)
if not definition.exists():
    print("ERROR: The system cannot find the file specified.", file=sys.stderr)
    sys.exit(1)
if verb == "/run":
    state.write_text("running")
elif verb == "/end":
    state.write_text("ready" if state.read_text() == "running" else state.read_text())
elif verb == "/change":
    state.write_text("disabled" if "/DISABLE" in args else "ready")
elif verb == "/delete":
    definition.unlink()
    state.unlink()
listening = tasks / (name + ".listening")
deadline = time.monotonic() + float(os.environ["HANG_GUARD"])
while listening.exists() and not (state.exists() and state.read_text() == "running"):
    if time.monotonic() > deadline:
        print("schtasks: " + name + "'s stand-in still listens", file=sys.stderr)
        sys.exit(1)
    time.sleep(0.02)
""",
    # Google Chrome where its installer puts it, or Chrome for Testing as this script unpacks it;
    # each fails to start when CHROME_FAILS names it, and never finishes starting when
    # CHROME_STICKS names it, or only on its first start when it names <kind>-once.
    "chrome": """
import time
kind = "testing" if "chrome-win64" in os.environ["STANDIN_SELF"] else "google"
say(kind + " chrome " + " ".join(args))
sticks = os.environ.get("CHROME_STICKS", "").split(",")
said = Path(os.environ["LOG"]).read_text("utf-8").splitlines()
starts = sum(line.startswith(kind + " chrome ") for line in said)
if kind in sticks or (kind + "-once" in sticks and starts == 1):
    time.sleep(float(os.environ["HANG_GUARD"]))
if kind in os.environ.get("CHROME_FAILS", "").split(","):
    print("[1:2:1203/1.2:FATAL:sandbox_win.cc(1)] The sandbox couldn't start.", file=sys.stderr)
    sys.exit(1)
print("<html><head></head><body></body></html>")
""",
    "pythonw": "",
    "cloud-computer": "",
}


class _Answers(BaseHTTPRequestHandler):
    """The engine's /health and Atlas's Chrome's /activity while its task runs: 200 given the
    profile's token or key, else 401, as theirs answer. While the engine's doesn't, it answers
    nothing; Atlas's Chrome's isn't listening then (_serve_chrome). The
    engine's token is the one client-here.json holds while the app uses another computer's Atlas,
    else client.json's."""

    atlas_home: Path
    task_state: Path

    def do_GET(self) -> None:
        if not self.task_state.exists() or self.task_state.read_text() != "running":
            self.close_connection = True
            return
        given = self.headers.get("Authorization", "")
        home = self.atlas_home
        if self.path == "/health":
            here, client = home / "client-here.json", home / "client.json"
            client = here if here.exists() else client
            token = json.loads(client.read_text())["token"] if client.exists() else None
            ok = token is not None and given == f"Bearer {token}"
        else:
            key = home / "credentials" / "atlas-chrome.key"
            ok = key.exists() and given == f"Bearer {key.read_text().strip()}"
        self.send_response(200 if ok else 401)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@dataclass
class Computer:
    home: Path
    source: Path
    fakes: Path
    env: dict[str, str]
    engine_port: int
    chrome_port: int

    @property
    def atlas_home(self) -> Path:
        return self.home / ".atlas"

    @property
    def install_dir(self) -> Path:
        return self.home / "AppData" / "Local" / "atlas"

    @property
    def keys(self) -> Path:
        return self.atlas_home / "keys.env"

    @property
    def tasks(self) -> Path:
        return Path(self.env["TASKS"])

    @property
    def google_chrome(self) -> Path:
        return self.home / "AppData" / "Local" / "Google" / "Chrome" / "Application" / "chrome.exe"

    @property
    def git(self) -> Path:
        return self.install_dir / "git" / GIT_VERSION / "cmd"

    @property
    def chrome_for_testing(self) -> Path:
        return self.install_dir / "chrome" / CHROME_VERSION / "chrome-win64" / "chrome.exe"

    def task(self, service: str) -> str:
        named = {"engine": "engine", "chrome": "Chrome"}[service]
        return f"Atlas {named} ({os.environ['USERNAME']})"

    def task_state(self, service: str) -> str | None:
        state = self.tasks / f"{self.task(service)}.state"
        return state.read_text() if state.exists() else None

    def task_definition(self, service: str) -> str:
        return (self.tasks / f"{self.task(service)}.xml").read_text(encoding="utf-16")

    def log(self) -> list[str]:
        path = Path(self.env["LOG"])
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def settings(self) -> dict[str, str]:
        lines = (self.install_dir / "settings").read_bytes().decode().split("\n")
        return dict(line.split("=", 1) for line in lines if line)

    def vault_keys(self) -> list[str]:
        lines = self.keys.read_text().splitlines()
        return [line.split("=", 1)[1] for line in lines if line.startswith("ATLAS_VAULT_KEY=")]

    def place(self, chrome: Path) -> None:
        chrome.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.env["STANDIN"], chrome)

    def install(self, *flags: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)]
            + list(flags),
            env={**self.env, **env},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=HANG_GUARD,
            cwd=self.home,
        )

    def paste(
        self, *flags: str, script: Path = SCRIPT, times: int = 1, **env: str
    ) -> subprocess.CompletedProcess[str]:
        """install.ps1 pasted into a PowerShell as `irm <its address> | iex` reads it, or with
        flags as `& ([scriptblock]::Create((irm <its address>))) <flags>`, its steps from this
        checkout (ATLAS_INSTALL_PARTS) unless `env` says otherwise; `times` pastes in the same
        PowerShell. What that PowerShell says after each paste is a line of its own, the last
        one last."""
        read = f"Get-Content -Raw '{script}'"
        pasted = (
            f"& ([scriptblock]::Create(({read}))) {' '.join(flags)}" if flags else f"{read} | iex"
        )
        pastes = "; ".join([f"{pasted}; 'still open, exit ' + $LASTEXITCODE"] * times)
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                pastes,
            ],
            env={**self.env, "ATLAS_INSTALL_PARTS": str(PARTS), **env},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=HANG_GUARD,
            cwd=self.home,
        )


# A commit GitHub doesn't have, as main's in GITHUB_REFS, so a fetch of its code fetches nothing.
MAIN_COMMIT = "feed" * 10

# What GitHub's info/refs reply says it can do, after the first ref's name and a NUL.
_CAPABILITIES = (
    b"multi_ack thin-pack side-band side-band-64k ofs-delta shallow deepen-since deepen-not"
    b" deepen-relative no-progress include-tag multi_ack_detailed allow-tip-sha1-in-want"
    b" allow-reachable-sha1-in-want no-done symref=HEAD:refs/heads/main filter"
    b" object-format=sha1 agent=git/github-e8bf84c4ed2c-Linux"
)

# GitHub's reply to info/refs for esoteria-hq/atlas (recorded 2026-12-05), trimmed to a few of its
# refs, with main's commit replaced by MAIN_COMMIT. Some branches only look like main: one whose
# name holds main's, and two named main in capitals, which anyone who can push could make and
# GitHub lists first, in byte order.
GITHUB_REFS = (
    b"001e# service=git-upload-pack\n"
    b"0000"
    b"0159287f5ad216914347299ca188c960b99e13211384 HEAD\x00" + _CAPABILITIES + b"\n"
    b"005acef5cd4bad36801ea20b9dc53d2876ee6a0bc144 refs/evidence/2026-12-03-10-57-53-129-885096\n"
    b"003dbad0bad0bad0bad0bad0bad0bad0bad0bad0bad0 refs/heads/MAIN\n"
    b"003dbad1bad1bad1bad1bad1bad1bad1bad1bad1bad1 refs/heads/Main\n"
    b"007f5e2c6e20f96095e70aa4ea32391ed27b7600dd1a refs/heads/gh-readonly-queue/main/pr-105-"
    b"287f5ad216914347299ca188c960b99e13211384\n"
    b"004b0c942dd1dd397136d556b69061445c7cf5436ee8 refs/heads/laptop/on-new-main\n"
    b"003d287f5ad216914347299ca188c960b99e13211384 refs/heads/main\n"
    b"0059354f204c3a0a8c81a5e8dae552941e0762b5eb8e refs/heads/perf/ci-connector-guide-profiles\n"
    b"0000"
).replace(b"287f5ad216914347299ca188c960b99e13211384", MAIN_COMMIT.encode())

# A reply with main as its first ref, as a repository without a HEAD would list it: main's line
# ends in the NUL before what GitHub can do, not in a newline.
GITHUB_REFS_MAIN_FIRST = (
    b"001e# service=git-upload-pack\n"
    b"0000"
    b"0164" + MAIN_COMMIT.encode() + b" refs/heads/main\x00" + _CAPABILITIES + b"\n"
    b"0059354f204c3a0a8c81a5e8dae552941e0762b5eb8e refs/heads/perf/ci-connector-guide-profiles\n"
    b"0000"
)

# install.ps1's GitHub addresses, which the stand-in's replace in the copies it serves.
GITHUB_REPOSITORY = "https://github.com/esoteria-hq/atlas"
GITHUB_FILES = "https://raw.githubusercontent.com/esoteria-hq/atlas"


@dataclass
class GitHub:
    """GitHub as a pasted install.ps1 reaches it, served here: `refs` as main's info/refs reply,
    and this checkout's install.ps1 and steps at MAIN_COMMIT. `pasted` is install.ps1 as GitHub
    serves it by name, with the stand-in's addresses for GitHub's. Every request's path is kept,
    in order, in `requests`."""

    pasted: Path
    requests: list[str]
    address: str


@contextmanager
def github(
    folder: Path, refs: bytes = GITHUB_REFS, missing: tuple[str, ...] = ()
) -> Generator[GitHub]:
    """GitHub's stand-in, with the files `missing` names (as `install.ps1`, or `<step>.ps1`) not
    found at MAIN_COMMIT."""
    files: dict[str, bytes] = {}

    class Answers(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.requests.append(self.path)
            body = files.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"Not Found")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    address = f"http://127.0.0.1:{server.server_address[1]}"
    script = (
        SCRIPT.read_text()
        .replace(GITHUB_REPOSITORY, f"{address}/repository")
        .replace(GITHUB_FILES, f"{address}/files")
    )
    folder.mkdir(parents=True, exist_ok=True)
    seen = GitHub(folder / "install.ps1", [], address)
    seen.pasted.write_text(script)
    at = f"/files/{MAIN_COMMIT}/scripts"
    files["/repository.git/info/refs?service=git-upload-pack"] = refs
    files[f"{at}/install.ps1"] = script.encode()
    for part in PARTS.glob("*.ps1"):
        files[f"{at}/install-windows/{part.name}"] = part.read_bytes()
    for name in missing:
        del files[f"{at}/install.ps1" if name == "install.ps1" else f"{at}/install-windows/{name}"]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield seen
    finally:
        server.shutdown()


def lines(output: str) -> list[list[str]]:
    """install.ps1's -Machine lines, each split into its fields."""
    return [line.split("\t") for line in output.splitlines()]


def windows_powershell_environment() -> dict[str, str]:
    """This process's environment without PSModulePath. Inherited from a PowerShell 7 that started
    the tests, as CI's does, it points Windows PowerShell 5.1 at modules it can't load, such as the
    one holding Get-AuthenticodeSignature. A PowerShell started on its own finds its own modules."""
    return {name: value for name, value in os.environ.items() if name.upper() != "PSMODULEPATH"}


def argv(command_line: str) -> list[str]:
    assert sys.platform == "win32"
    count = ctypes.c_int()
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.restype = ctypes.POINTER(ctypes.c_wchar_p)
    words = split(command_line, ctypes.byref(count))
    return [words[i] for i in range(count.value)]


def task(pc: Computer, service: str) -> ElementTree.Element:
    return ElementTree.fromstring(pc.task_definition(service).split("?>", 1)[1])


def runs(definition: ElementTree.Element) -> list[str]:
    action = definition.find(f"{TASK}Actions/{TASK}Exec")
    assert action is not None
    return [
        action.findtext(f"{TASK}Command") or "",
        *argv(action.findtext(f"{TASK}Arguments") or ""),
    ]


def call(part: str, command: str) -> str:
    """What `command` prints in Windows PowerShell with one of install.ps1's steps loaded as
    install.ps1 loads it: for what the harness can't make real, such as an old PowerShell."""
    load = f"$ErrorActionPreference = 'Stop'; . '{PARTS / part}.ps1'; . '{PARTS / 'common'}.ps1'"
    ran = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            f"{load}; {command}",
        ],
        env=windows_powershell_environment(),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=HANG_GUARD,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return ran.stdout.strip()


def stand_in(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    source, program = folder / "StandIn.cs", folder / "standin.exe"
    source.write_text(STAND_IN)
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            f"Add-Type -Path '{source}' -OutputAssembly '{program}' -OutputType ConsoleApplication",
        ],
        check=True,
        capture_output=True,
        timeout=HANG_GUARD,
    )
    return program


def _serve(atlas_home: Path, task_state: Path, port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    answers = type("Answers", (_Answers,), {"atlas_home": atlas_home, "task_state": task_state})
    server = ThreadingHTTPServer(("127.0.0.1", port), answers)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def _reserved(port: int) -> socket.socket | None:
    """A socket bound to 127.0.0.1:`port` that doesn't listen: connections there are refused, as
    where nothing listens, and no other server takes the port. None when something has it."""
    held = socket.socket()
    try:
        held.bind(("127.0.0.1", port))
    except OSError:
        held.close()
        return None
    return held


def _serve_chrome(
    atlas_home: Path, tasks: Path, user: str, reserve: socket.socket
) -> threading.Event:
    """Atlas's Chrome's server, listening as the real one does: only while its task runs, on the
    port the task's --port names, with <task>.listening there while it does, for schtasks' /End
    to wait on. Its usual port (`reserve`'s) stays reserved while it doesn't listen there. Setting
    the event stops it."""
    name = f"Atlas Chrome ({user})"
    state, definition = tasks / f"{name}.state", tasks / f"{name}.xml"
    listening_file = tasks / f"{name}.listening"
    usual = reserve.getsockname()[1]
    done = threading.Event()

    def running_port() -> int | None:
        try:
            if state.read_text() != "running":
                return None
            named = re.search(r"--port (\d+)", definition.read_text(encoding="utf-16"))
        except (OSError, UnicodeError):
            return None
        return int(named[1]) if named else None

    def follow(reserve: socket.socket | None) -> None:
        server, listening = None, None
        while not done.is_set():
            time.sleep(0.02)
            wanted = running_port()
            if server and listening != wanted:
                server.shutdown()
                server.server_close()
                listening_file.unlink(missing_ok=True)
                if listening == usual:
                    reserve = _reserved(usual)
                server, listening = None, None
            if wanted and not server:
                if wanted == usual and reserve:
                    reserve.close()
                    reserve = None
                with contextlib.suppress(OSError):
                    server, listening = _serve(atlas_home, state, wanted)[0], wanted
                    listening_file.write_text(str(wanted))
        if server:
            server.shutdown()
            server.server_close()
            listening_file.unlink(missing_ok=True)
        if reserve:
            reserve.close()

    threading.Thread(target=follow, args=(reserve,), daemon=True).start()
    return done


def _engine_and_the_port_after(
    atlas_home: Path, tasks: Path, user: str
) -> tuple[ThreadingHTTPServer, socket.socket]:
    """The engine's server, and the next port reserved for Atlas's Chrome, as install.ps1 moves
    Atlas's Chrome to the next port when the engine has its own."""
    while True:
        engine, port = _serve(atlas_home, tasks / f"Atlas engine ({user}).state")
        reserve = _reserved(port + 1)
        if reserve:
            return engine, reserve
        engine.shutdown()
        engine.server_close()


def computer(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    """A PC with Google Chrome installed for this user, the git an install from before fetched
    and Atlas's code in a folder, its engine and Atlas's Chrome answering on a port and the one
    after it, which the settings name as an install from before would have left them."""
    home, source, fakes = tmp_path / "home", tmp_path / "atlas-source", tmp_path / "fakes"
    for folder in (home / "AppData" / "Local", source / "cloud_computer", fakes):
        folder.mkdir(parents=True)
    (source / "pyproject.toml").write_text('[project]\nname = "atlas"\n')
    (source / "cloud_computer" / "pyproject.toml").write_text(
        '[project]\nname = "cloud-computer"\n'
    )
    (source / "VERSION").write_text("first\n")
    for name, body in FAKES.items():
        (fakes / f"{name}.py").write_text(_SAY + body)
        shutil.copy(standin, fakes / f"{name}.exe")
    tasks, user = tmp_path / "tasks", os.environ["USERNAME"]
    engine, reserve = _engine_and_the_port_after(home / ".atlas", tasks, user)
    chrome = _serve_chrome(home / ".atlas", tasks, user, reserve)
    engine_port = engine.server_address[1]
    chrome_port = engine_port + 1
    env = {
        name: value
        for name, value in windows_powershell_environment().items()
        if name.upper() not in ("ATLAS_HOME", "ATLAS_INSTALL_DIR", "VIRTUAL_ENV", "PYTHONUTF8")
    }
    env.update(
        {
            "USERPROFILE": str(home),
            "LOCALAPPDATA": str(home / "AppData" / "Local"),
            "ProgramFiles": str(tmp_path / "Program Files"),
            "ProgramFiles(x86)": str(tmp_path / "Program Files (x86)"),
            "PATH": f"{fakes};{os.environ['PATH']}",
            "ATLAS_INSTALL_UV": str(fakes / "uv.exe"),
            "ATLAS_INSTALL_NO_PATH": "1",
            "ATLAS_WINDOWS_APP_FEED": "none",
            "FAKES": str(fakes),
            "FAKE_PYTHON": sys.executable,
            "STANDIN": str(standin),
            "LOG": str(tmp_path / "log"),
            "TASKS": str(tasks),
            "HANG_GUARD": str(HANG_GUARD),
        }
    )
    pc = Computer(home, source, fakes, env, engine_port, chrome_port)
    pc.place(pc.google_chrome)
    pc.place(pc.git / "git.exe")
    ports = f"port={engine_port}\nchrome_port={chrome_port}\n"
    (pc.install_dir / "settings").write_bytes(ports.encode())
    try:
        yield pc
    finally:
        engine.shutdown()
        chrome.set()
