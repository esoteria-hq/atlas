"""The Windows installer's test computer (tests/scripts/test_install_ps1.py): scripts/install.ps1
run by Windows PowerShell 5.1 as the app runs it (-File) or as a person pastes it (iex), in a home
of its own. uv, the engine
(`atlas`), Atlas's Chrome's service, schtasks and Chrome are stand-ins that record how they were
run: one small program, compiled here, that runs the Python fake named after it. Task Scheduler's
stand-in keeps each task's definition and state as files. The engine's /health and Atlas's
Chrome's /activity are answered by servers here, as the real ones answer them. Windows only."""

import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.waits import HANG_GUARD

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install.ps1"
PARTS = SCRIPT.parent / "install-windows"
CHROME_VERSION = "158.0.8127.88"
GIT_VERSION = "2.56.1"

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
    # `uv sync` makes the environment: the engine's `atlas` and the pythonw its tasks run, or in
    # cloud_computer\ the service's `cloud-computer`.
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
    shutil.copy(standin, scripts / "atlas.exe")
    shutil.copy(standin, scripts / "pythonw.exe")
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
    "schtasks": """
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
""",
    # Google Chrome where its installer puts it, or Chrome for Testing as this script unpacks it;
    # each fails to start when CHROME_FAILS names it.
    "chrome": """
kind = "testing" if "chrome-win64" in os.environ["STANDIN_SELF"] else "google"
say(kind + " chrome " + " ".join(args))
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
    profile's token or key, else 401, as theirs answer. While it doesn't, nothing answers."""

    atlas_home: Path
    task_state: Path

    def do_GET(self) -> None:
        if not self.task_state.exists() or self.task_state.read_text() != "running":
            self.close_connection = True
            return
        given = self.headers.get("Authorization", "")
        home = self.atlas_home
        if self.path == "/health":
            client = home / "client.json"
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
        """A Chrome stand-in at `chrome`."""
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

    def paste(self, **env: str) -> subprocess.CompletedProcess[str]:
        """install.ps1 pasted into a PowerShell as `irm <its address> | iex` reads it, its steps
        from this checkout (ATLAS_INSTALL_PARTS); what that PowerShell says after it is the last
        line."""
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                f"Get-Content -Raw '{SCRIPT}' | iex; 'still open, exit ' + $LASTEXITCODE",
            ],
            env={**self.env, "ATLAS_INSTALL_PARTS": str(PARTS), **env},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=HANG_GUARD,
            cwd=self.home,
        )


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
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=HANG_GUARD,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return ran.stdout.strip()


def stand_in(folder: Path) -> Path:
    """The stand-in program, compiled with the C# compiler Windows PowerShell carries."""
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


def _serve_both(atlas_home: Path, tasks: Path, user: str) -> tuple[ThreadingHTTPServer, ...]:
    """The engine's server and Atlas's Chrome's on the port after it, as install.ps1 moves Atlas's
    Chrome to the next port when the engine has its own."""
    while True:
        engine, port = _serve(atlas_home, tasks / f"Atlas engine ({user}).state")
        try:
            chrome, _ = _serve(atlas_home, tasks / f"Atlas Chrome ({user}).state", port + 1)
        except OSError:
            engine.shutdown()
            continue
        return engine, chrome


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
    engine, chrome = _serve_both(home / ".atlas", tasks, user)
    engine_port, chrome_port = engine.server_address[1], chrome.server_address[1]
    env = {
        name: value
        for name, value in os.environ.items()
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
            "FAKES": str(fakes),
            "FAKE_PYTHON": sys.executable,
            "STANDIN": str(standin),
            "LOG": str(tmp_path / "log"),
            "TASKS": str(tasks),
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
        chrome.shutdown()
