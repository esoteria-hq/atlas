"""The installer's test computer (tests/scripts/test_install*.py): scripts/install.sh run as
`curl … | bash` runs it, the script on stdin, its steps this checkout's (ATLAS_INSTALL_PARTS)
unless a test serves them from a GitHub stand-in (`github`). The code comes from a local
repository; uv, the engine (`atlas`), launchctl, systemctl, curl, uname, unzip, sysctl and an
installed Chrome are stand-ins on PATH that record how they were run. The host's own programs are
on PATH too, but never its Chrome or Chromium. The computer's distribution is Debian's unless a
test writes another into its os-release (`Computer.os_release`), and it is no container unless a
test puts a container's mark in its `system_root`."""

import base64
import contextlib
import datetime
import hashlib
import io
import ipaddress
import json
import os
import random
import re
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.waits import HANG_GUARD

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install.sh"
# Its steps, which a piped install.sh reads where ATLAS_INSTALL_PARTS says.
PARTS = SCRIPT.parent / "install-unix"
# The keys the installer checks a Linux feed's signature against, a copy of the key file, in its
# step for the app.
KEYS_PART = PARTS / "app.sh"
EMBEDDED_KEYS = re.compile(r"^LINUX_UPDATE_KEYS='([^']*)'$", re.M)
MAC_LABEL = "ai.esoteria.atlas.engine"
KEYCHAIN_SERVICE = "ai.esoteria.atlas"
CHROME_LABEL = "ai.esoteria.atlas.chrome"
CHROME_NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
SYSTEMD_PROGRAMS = ("systemctl", "journalctl", "loginctl")
# A container's first process (`sleep infinity`) adopts each orphan and never reaps one.
NEVER_REAPS = """import ctypes, subprocess, sys
PR_SET_CHILD_SUBREAPER = 36
ctypes.CDLL(None).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
sys.exit(subprocess.run(sys.argv[1:]).returncode)
"""
REPORTED = """until grep -qs '^engine ' "$SERVED" && grep -qs '^chrome ' "$SERVED"; do
  sleep 0.05
done"""
CHROME_FOR_TESTING = (
    "https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.88/linux64/"
    "chrome-linux64.zip"
)

FAKES = {
    # `uv sync` makes the environment: an `atlas` stand-in and the tests' own Python, which reads
    # client.json and the profile's database as the installed one does, or in cloud_computer/ the
    # service's `cloud-computer`. With KILL_INSTALL there it kills the install, as a closed
    # terminal or a lost power cut it short.
    "uv": f"""[ -n "${{FAIL_UV:-}}" ] && exit 1
mkdir -p .venv/bin
if [ "${{PWD##*/}}" = cloud_computer ]; then
  [ -n "${{KILL_INSTALL:-}}" ] && kill -KILL 0
  echo "uv $* in cloud_computer" >> "$LOG"
  cat > .venv/bin/cloud-computer <<'SERVICE'
#!/bin/sh
echo "chrome $$ $*" >> "$SERVED"
[ -n "${{LOUD:-}}" ] &&
  {{ yes "Atlas's Chrome says a line" | head -c "$LOUD"; echo "its last line"; }}
exec sleep 600
SERVICE
  chmod +x .venv/bin/cloud-computer
  exit 0
fi
echo "uv $*" >> "$LOG"
if [ -n "${{UV_SAYS:-}}" ]; then
  # uv 0.11.2 colours its download lines when FORCE_COLOR is set, unless told `--color never`.
  paint=$'s/^( ?)(Downloading|Downloaded)/\\\\1\\e[36m\\e[1m\\\\2\\e[0m\\e[39m/'
  [ -n "${{FORCE_COLOR:-}}" ] || paint=
  case " $* " in *" --color never "*) paint= ;; esac
  sed -E "$paint" "$UV_SAYS" >&2
  # A last line with no newline reaches install.log only once uv ends.
  [ -z "$(tail -c 1 "$UV_SAYS")" ] && for _ in $(seq 50); do
    grep -qxF -- "$(tail -n 1 "$UV_SAYS")" ../install.log &&
      {{ echo "uv saw what it said in install.log while it ran" >> "$LOG"; break; }}
    sleep 0.1
  done
fi
printf '#!/bin/sh\nexec "%s" "$@"\n' {sys.executable} > .venv/bin/python
chmod +x .venv/bin/python
cp "$FAKES/atlas-engine" .venv/bin/atlas
""",
    "atlas-engine": """echo "atlas $* ATLAS_HOME=$ATLAS_HOME" >> "$LOG"
[ "$1" = serve ] && [ -n "${LOUD:-}" ] &&
  { yes "the engine says a line" | head -c "$LOUD"; echo "its last line"; }
[ "$1" = serve ] && echo "engine $$ ${ATLAS_VAULT_KEY:-} $*" >> "$SERVED" &&
  { [ -n "${REFUSES:-}" ] && exit 78; exec sleep 600; }
# `atlas model` says what RUNS_ON holds: the line for a profile already on a model that works.
[ "$1" = model ] && [ -n "${RUNS_ON:-}" ] && echo "$RUNS_ON"
# `atlas connect --address A` prints a code naming A, or with NO_CONNECT_CODE refuses as where the
# app here connects to no Atlas on this computer.
if [ "$1" = connect ]; then
  [ -n "${NO_CONNECT_CODE:-}" ] && { echo "atlas connect: Atlas isn't set up here" >&2; exit 1; }
  printf 'The connect code of Atlas on this computer.\\n\\natlas1_secret-for-%s\\n' "$3"
fi
if [ "$1" = setup ]; then
  printf '{"server_url": "%s", "token": "made-by-setup", "self_hosted": true}' "$3" \\
    > "$ATLAS_HOME/client.json"
  echo hash > "$ATLAS_HOME/token.sha256"
fi
# `atlas chrome set-up` makes Atlas's Chrome's key once and writes its hash and the config line.
[ "$1" = chrome ] && [ "$2" = off ] && [ -n "${FAIL_CHROME_OFF:-}" ] && exit 1
if [ "$1" = chrome ] && [ "$2" = set-up ]; then
  [ -n "${FAIL_CHROME_SET_UP:-}" ] && exit 1
  mkdir -p "$ATLAS_HOME/credentials" "$ATLAS_HOME/atlas-chrome"
  key="$ATLAS_HOME/credentials/atlas-chrome.key"
  [ -f "$key" ] || od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$key"
  { printf 'the hash of '; cat "$key"; } > "$ATLAS_HOME/atlas-chrome/key.sha256"
  echo "atlas_chrome: http://127.0.0.1:$4" > "$ATLAS_HOME/config.yaml"
fi
""",
    # launchd: a booted-out job keeps exiting a while; its label can't be bootstrapped till then.
    "launchctl": """echo "launchctl $*" >> "$LOG"
mkdir -p "$LAUNCHD"
case "$1" in bootstrap) label=$(basename "$3" .plist) ;; *) label=${2##*/} ;; esac
job="$LAUNCHD/$label"
state=""
[ -f "$job" ] && read -r state until < "$job"
if [ "$state" = exiting ] && [ "$(date +%s)" -ge "$until" ]; then rm -f "$job"; state=""; fi
case "$1" in
  bootstrap)
    if [ -n "$state" ]; then echo "Bootstrap failed: 5: Input/output error" >&2; exit 5; fi
    echo running > "$job" ;;
  bootout)
    [ -n "$state" ] || { echo "Boot-out failed: 3: No such process" >&2; exit 3; }
    [ "$state" = running ] && echo "exiting $(( $(date +%s) + 2 ))" > "$job" ;;
  print)
    [ -n "$state" ] || { echo "Bad request." >&2; exit 113; }
    echo "state = $state" ;;
esac
exit 0
""",
    "systemctl": """echo "systemctl $*" >> "$LOG"
if [ -n "${NO_SYSTEMD:-}" ]; then
  echo "System has not been booted with systemd as init system (PID 1). Can't operate." >&2
  echo "Failed to connect to bus: Host is down" >&2
  exit 1
fi
[ "$*" = "--user is-system-running" ] && echo running
[ -n "${FAIL_CHROME_SERVICE:-}" ] && [ "$*" = "--user restart atlas-chrome.service" ] && exit 1
exit 0
""",
    "journalctl": "",
    "xcode-select": "echo /Library/Developer/CommandLineTools\n",
    "docker": 'echo "docker $*" >> "$LOG"\n',
    "curl": """chrome_key=$(cat "$HOME/.atlas/credentials/atlas-chrome.key" 2>/dev/null)
# A port REAL_PORTS lists is held by a real program here (another_program): the host's curl asks it.
host_curl="$(dirname "$FAKES")/host-tools/curl"
for arg in "$@"; do
  for real in ${REAL_PORTS:-}; do
    case "$arg" in http*://127.0.0.1:"$real"/*) exec "$host_curl" "$@" ;; esac
  done
done
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out=$2; shift ;;
    http*) url=$1 ;;
    *made-by-setup*|*kept-token*) authorized=yes ;;
    "Authorization: Bearer $chrome_key") [ -n "$chrome_key" ] && authorized=yes ;;
  esac
  shift
done
# Another user's Atlas's Chrome holds each port FOREIGN_PORTS lists: it refuses this one's key.
# Any other port is this profile's own Chrome's once its key is made: 200 given the key, else 401.
# Before that nothing listens there (curl's 7).
case "${url:-}" in
  */activity)
    for foreign in ${FOREIGN_PORTS:-}; do
      case "$url" in *"127.0.0.1:$foreign/"*) printf 401; exit 0 ;; esac
    done
    [ -n "$chrome_key" ] || { printf 000; exit 7; }
    [ -n "${authorized:-}" ] && printf 200 || printf 401
    exit 0 ;;
esac
if [ "${out:-/dev/null}" != /dev/null ]; then
  echo "download $url" >> "$LOG"
  case "$url" in
    */latest-linux*.yml) [ -n "${LINUX_FEED:-}" ] && cp "$LINUX_FEED" "$out" && exit 0; exit 22 ;;
    */latest-linux*.yml.sig)
      [ -n "${LINUX_FEED_SIG:-}" ] && cp "$LINUX_FEED_SIG" "$out" && exit 0; exit 22 ;;
    *.AppImage) [ -n "${LINUX_APP:-}" ] && cp "$LINUX_APP" "$out" && exit 0; exit 22 ;;
    */astral-sh/uv/*) [ -n "${UV_RELEASE:-}" ] && cp "$UV_RELEASE" "$out" && exit 0 ;;
    https://registry.npmjs.org/*)
      packed="${NPM_PACKAGES:-}/${url##*/}"
      [ -f "$packed" ] && cp "$packed" "$out" && exit 0; exit 22 ;;
  esac
  echo "not chrome" > "$out"
  exit 0
fi
[ -n "${authorized:-}" ] && printf 200 || printf 401
""",
    "unzip": 'echo "unzip $*" >> "$LOG"\n',
    "google-chrome": 'echo "google-chrome $*" >> "$LOG"\n',
    # Ubuntu 23.10 and later restrict unprivileged user namespaces with AppArmor when this is 1.
    "sysctl": """[ "$*" = "-n kernel.apparmor_restrict_unprivileged_userns" ] || exit 255
echo "${USERNS_RESTRICTED:-0}"
""",
    "uname": '[ "$1" = -s ] && echo "$FAKE_OS" || echo "${FAKE_ARCH:-x86_64}"\n',
    # A Mac's `security` over the login Keychain's generic passwords, one file each in the
    # computer's keychain/ folder, found from its own path since a launch agent's shell is given no
    # LOG or HOME. `-i` reads commands from stdin, as the installer gives it a key. With
    # LOCKED_KEYCHAIN it refuses to add or read, as over SSH or when the user presses Deny; with
    # READS_BACK_WRONG a read answers another value. It writes down how it was run, but never a
    # password.
    "security": """keychain=$(dirname "$0")/../keychain
mkdir -p "$keychain"
run() {
  command=$1; shift
  service=""; account=""; password=""
  while [ $# -gt 0 ]; do
    case "$1" in
      -s) service=$2; shift ;;
      -a) account=$2; shift ;;
      -w) [ "$command" = add-generic-password ] && { password=$2; shift; } ;;
    esac
    shift
  done
  [ -n "${LOG:-}" ] && echo "security $command -s $service -a $account" >> "$LOG"
  item="$keychain/$service.$account"
  case "$command" in
    add-generic-password)
      if [ -n "${LOCKED_KEYCHAIN:-}" ]; then
        echo "security: SecKeychainItemCreateFromContent: User interaction is not allowed." >&2
        return 1
      fi
      printf '%s' "$password" > "$item" ;;
    find-generic-password)
      if [ -n "${LOCKED_KEYCHAIN:-}" ]; then
        echo "security: SecKeychainSearchCopyNext: User interaction is not allowed." >&2
        return 36
      fi
      if [ ! -f "$item" ]; then
        echo "security: The specified item could not be found in the keychain." >&2
        return 44
      fi
      if [ -n "${READS_BACK_WRONG:-}" ]; then echo not-the-key; else cat "$item"; echo; fi ;;
    delete-generic-password)
      [ -f "$item" ] || return 44
      rm -f "$item" ;;
  esac
}
if [ "$1" = -i ]; then
  while read -r line; do run $line; done
  exit 0
fi
run "$@"
""",
}


@dataclass
class Computer:
    home: Path
    source: Path
    env: dict[str, str]
    update_keys: str | None = None

    @property
    def parts(self) -> Path:
        """The installer's steps: this checkout's, or a copy carrying the test's keys."""
        if self.update_keys is None:
            return PARTS
        copy = self.home.parent / "install-unix"
        shutil.copytree(PARTS, copy, dirs_exist_ok=True)
        keys = f"LINUX_UPDATE_KEYS='{self.update_keys}'"
        (copy / KEYS_PART.name).write_text(EMBEDDED_KEYS.sub(lambda _: keys, KEYS_PART.read_text()))
        return copy

    @property
    def atlas_home(self) -> Path:
        return self.home / ".atlas"

    @property
    def install_dir(self) -> Path:
        return self.home / ".local" / "share" / "atlas"

    @property
    def atlas(self) -> Path:
        return self.install_dir / "code" / ".venv" / "bin" / "atlas"

    @property
    def command(self) -> Path:
        """Where a terminal finds the `atlas` command."""
        return self.home / ".local" / "bin" / "atlas"

    @property
    def os_release(self) -> Path:
        return self.system_root / "etc" / "os-release"

    @property
    def system_root(self) -> Path:
        """The folder the installer reads as /: its distribution and a container's mark."""
        return Path(self.env["ATLAS_INSTALL_SYSTEM_ROOT"])

    @property
    def keys(self) -> Path:
        return self.atlas_home / "keys.env"

    def vault_keys(self) -> list[str]:
        """Each ATLAS_VAULT_KEY the profile's key file holds, in order."""
        lines = self.keys.read_text().splitlines()
        return [line.split("=", 1)[1] for line in lines if line.startswith("ATLAS_VAULT_KEY=")]

    @property
    def keychain_item(self) -> Path:
        """Where the stand-in `security` keeps the default profile's (~/.atlas) Vault key item."""
        return self.keychain / f"{KEYCHAIN_SERVICE}.ATLAS_VAULT_KEY"

    @property
    def keychain(self) -> Path:
        return Path(self.env["FAKES"]).parent / "keychain"

    def keychain_key(self) -> str | None:
        """The default profile's Vault key in the login Keychain, or None."""
        return self.keychain_item.read_text() if self.keychain_item.exists() else None

    def keychain_keys(self) -> dict[str, str]:
        """Every Vault key the login Keychain holds, by its item's account."""
        prefix = f"{KEYCHAIN_SERVICE}."
        found = sorted(self.keychain.glob(prefix + "*")) if self.keychain.exists() else []
        return {item.name.removeprefix(prefix): item.read_text() for item in found}

    def log(self) -> list[str]:
        path = Path(self.env["LOG"])
        return path.read_text().splitlines() if path.exists() else []

    def served(self, name: str) -> list[tuple[int, str]]:
        """Each start of the engine or Atlas's Chrome (`name`) the services made, in order: its
        process id and what it wrote down (the engine's Vault key and arguments, Chrome's
        arguments)."""
        path = Path(self.env["SERVED"])
        lines = path.read_text().splitlines() if path.exists() else []
        return [
            (int(line.split(" ", 2)[1]), line.split(" ", 2)[2])
            for line in lines
            if line.split(" ", 1)[0] == name
        ]

    def running(self, name: str) -> list[int]:
        """The process ids of `name`'s starts that still run."""
        return [pid for pid, _ in self.served(name) if alive(pid)]

    def stop_what_it_started(self) -> None:
        """Kills the process group of each start still running, so no test leaves one behind."""
        for name in ("engine", "chrome"):
            for pid in self.running(name):
                with contextlib.suppress(ProcessLookupError):
                    group = os.getpgid(pid)
                    if group != os.getpgid(0):
                        os.killpg(group, signal.SIGKILL)

    def mac_engine(self) -> str | None:
        """The engine's job as `launchctl print` shows it (running or exiting), or None when
        launchd has no such job."""
        printed = subprocess.run(
            [f"{self.env['FAKES']}/launchctl", "print", f"gui/{os.getuid()}/{MAC_LABEL}"],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=HANG_GUARD,
        )
        return printed.stdout.split("= ")[1].strip() if printed.returncode == 0 else None

    def install(self, *flags: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
        env = {"ATLAS_INSTALL_PARTS": str(self.parts)}
        if path is not None:
            env["PATH"] = path
        return self.pipe(SCRIPT.read_text(), *flags, **env)

    def pipe(self, script: str, *flags: str, **env: str) -> subprocess.CompletedProcess[str]:
        """`script` piped into bash, as `curl … | bash -s -- <flags>` runs it, with `env` added to
        the computer's."""
        return subprocess.run(
            ["bash", "-s", "--", *flags],
            input=script,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=self.home,
            start_new_session=True,
        )

    def install_where_nothing_reaps(self, *runs: list[str]) -> subprocess.CompletedProcess[str]:
        """Runs the installer with each list of flags in turn, each once the services the one
        before started have reported themselves (`served`), stopping at the first that fails,
        inside a container whose first process never reaps (NEVER_REAPS): every service it
        started and stopped stays a zombie until the last run ends."""
        each = [f"bash -s -- {shlex.join(flags)} < {shlex.quote(str(SCRIPT))}" for flags in runs]
        return subprocess.run(
            [sys.executable, "-c", NEVER_REAPS, "sh", "-c", f" && {REPORTED} && ".join(each)],
            env={**self.env, "ATLAS_INSTALL_PARTS": str(self.parts)},
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=self.home,
        )


def alive(pid: int) -> bool:
    """Whether process `pid` runs: there, and not a zombie waiting to be reaped."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def commit(repo: Path, words: str) -> str:
    (repo / "VERSION").write_text(words + "\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", words)
    return git(repo, "rev-parse", "HEAD")


def packed(name: str, version: str) -> bytes:
    """A made-up npm package: its package.json and license under `package/`, as npm packs one."""
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w:gz") as tar:
        for path, said in (
            ("package/package.json", json.dumps({"name": name, "version": version}).encode()),
            ("package/LICENSE", f"{name}'s license\n".encode()),
        ):
            info = tarfile.TarInfo(path)
            info.size = len(said)
            tar.addfile(info, io.BytesIO(said))
    return held.getvalue()


def integrity(tarball: bytes) -> str:
    """npm's SHA-512 integrity of `tarball`, as a lockfile pins it."""
    return "sha512-" + base64.b64encode(hashlib.sha512(tarball).digest()).decode()


def computer(tmp_path: Path, os_name: str = "Linux") -> Computer:
    home, source, fakes = tmp_path / "home", tmp_path / "atlas-source", tmp_path / "fakes"
    home.mkdir()
    source.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True)
    (source / "cloud_computer").mkdir()
    (source / "cloud_computer" / "pyproject.toml").write_text(
        '[project]\nname = "cloud-computer"\n'
    )
    commit(source, "first")
    fakes.mkdir()
    tools = tmp_path / "host-tools"
    tools.mkdir()
    for folder in (Path("/usr/bin"), Path("/bin")):
        for program in folder.iterdir():
            if program.name in CHROME_NAMES + SYSTEMD_PROGRAMS:
                continue
            if not (tools / program.name).exists():
                (tools / program.name).symlink_to(program)
    if not (tools / "timeout").exists():
        # A Mac has no GNU timeout; perl's alarm outlives the exec, as timeout's limit does.
        (tools / "timeout").write_text("#!/bin/sh\nexec perl -e 'alarm shift; exec @ARGV' \"$@\"\n")
        (tools / "timeout").chmod(0o755)
    for name, body in FAKES.items():
        (fakes / name).write_text("#!/bin/bash\n" + body)
        (fakes / name).chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{fakes}:{tools}",
        "LOG": str(tmp_path / "log"),
        "FAKES": str(fakes),
        "LAUNCHD": str(tmp_path / "launchd"),
        "FAKE_OS": os_name,
        "ATLAS_INSTALL_UV": str(fakes / "uv"),
        "LANG": "C.UTF-8",
        "SHELL": "/bin/zsh" if os_name == "Darwin" else "/bin/bash",
        "ATLAS_INSTALL_SYSTEM_ROOT": str(tmp_path / "system"),
        "SERVED": str(tmp_path / "served"),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    (tmp_path / "system" / "etc").mkdir(parents=True)
    (tmp_path / "system" / "etc" / "os-release").write_text(
        'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\n'
    )
    if os_name == "Darwin":
        mac_chrome = home / "Applications" / "Google Chrome.app" / "Contents" / "MacOS"
        mac_chrome.mkdir(parents=True)
        (mac_chrome / "Google Chrome").write_text("#!/bin/sh\n")
        (mac_chrome / "Google Chrome").chmod(0o755)
    return Computer(home, source, env)


def unit_lines(computer: Computer, name: str = "atlas.service") -> dict[str, list[str]]:
    unit = computer.home / ".config" / "systemd" / "user" / name
    found: dict[str, list[str]] = {}
    for line in unit.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            found.setdefault(key, []).append(value)
    return found


def installed_chrome(computer: Computer) -> Path:
    """The Chrome each computer has installed: Google Chrome's app on a Mac, else the stand-in."""
    if computer.env["FAKE_OS"] == "Darwin":
        return computer.home / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    return Path(computer.env["FAKES"]) / "google-chrome"


def chrome_service_arguments(computer: Computer, chrome: Path | None = None) -> list[str]:
    """The service's command, naming the Chrome it runs: `chrome`, else the installed one."""
    data = computer.atlas_home / "atlas-chrome"
    return [
        str(computer.install_dir / "code" / "cloud_computer" / ".venv" / "bin" / "cloud-computer"),
        "serve",
        "--this-computer",
        "--data-dir",
        str(data),
        "--key-hash-file",
        str(data / "key.sha256"),
        "--port",
        "8791",
        "--chrome",
        str(chrome or installed_chrome(computer)),
    ]


def chrome_unit(linux: Computer) -> Path:
    return linux.home / ".config" / "systemd" / "user" / "atlas-chrome.service"


def a_program(computer: Computer, name: str, body: str) -> Path:
    """A program called `name` among the stand-ins, running `body`."""
    program = Path(computer.env["FAKES"]) / name
    program.write_text("#!/bin/bash\n" + body)
    program.chmod(0o755)
    return program


@contextlib.contextmanager
def another_program(kind: str, listens_once: Path | None = None) -> Generator[int]:
    """A program that isn't Atlas's Chrome holding a port on 127.0.0.1 whose next port is free, for
    as long as the block runs: `silent` takes each connection and never answers, `banner` answers
    each with an SSH greeting and hangs up, `http200` answers every request with 200 (a web app's
    development server), `anyauth` answers 401 to a request with no Authorization header and 200
    to one with any key (a mock API that checks only that a credential is there). With
    `listens_once` it refuses connections until that file exists, as a program that takes the port
    later does. Yields the port, one below the ports Windows (49152 on) and Linux (32768 on) give
    outgoing connections: on the dev VM one of Windows's own took the port after it before Atlas's
    Chrome could listen there."""
    while True:
        held = socket.socket()
        if sys.platform == "win32":
            # The Windows harness's stand-in Chrome asks to reuse addresses, which there would let
            # it share this port; the real one can't.
            held.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        port = random.randrange(20000, 32000)
        with socket.socket() as after:
            try:
                held.bind(("127.0.0.1", port))
                after.bind(("127.0.0.1", port + 1))
                break
            except OSError:
                held.close()
    done = threading.Event()

    def answer(conn: socket.socket) -> None:
        if kind == "banner":
            conn.sendall(b"SSH-2.0-OpenSSH_9.6\r\n")
            return
        conn.settimeout(HANG_GUARD)
        asked = b""
        while b"\r\n\r\n" not in asked and (part := conn.recv(65536)):
            asked += part
        page = b"<!doctype html><title>app</title>"
        keyless = b"\r\nauthorization:" not in asked.lower()
        status = b"401 Unauthorized" if kind == "anyauth" and keyless else b"200 OK"
        conn.sendall(
            b"HTTP/1.1 "
            + status
            + b"\r\nContent-Type: text/html\r\nConnection: close\r\n"
            + f"Content-Length: {len(page)}\r\n\r\n".encode()
            + page
        )

    def serve() -> None:
        if listens_once:
            while not listens_once.exists():
                if done.is_set():
                    return
                time.sleep(0.02)
            held.listen(64)
        while kind != "silent" and not done.is_set():
            with contextlib.suppress(OSError):
                conn, _ = held.accept()
                with conn:
                    answer(conn)

    if not listens_once:
        held.listen(64)
    threading.Thread(target=serve, daemon=True).start()
    try:
        yield port
    finally:
        done.set()
        # Wakes the accept the program waits in, so it sees `done` and gives the port back.
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=HANG_GUARD).close()
        held.close()


# install.sh's GitHub addresses, which the stand-in's replace in the copies it serves.
GITHUB_REPOSITORY = "https://github.com/esoteria-hq/atlas"
GITHUB_FILES = "https://raw.githubusercontent.com/esoteria-hq/atlas"


@dataclass
class GitHub:
    """GitHub as a piped install.sh reaches it, served here over https: `refs` as main's info/refs
    reply, and this checkout's install.sh and steps at `commit`. `piped` is install.sh as GitHub
    serves it by name, with the stand-in's addresses for GitHub's. `reach` is what the computer
    needs to reach it: its port in REAL_PORTS, so the fake curl asks it with the host's curl, and
    its certificate as curl's CURL_CA_BUNDLE. Every request's path is kept, in order, in
    `requests`; `plain` is the same files over plain http, its requests in `plain_requests`."""

    piped: str
    requests: list[str]
    address: str
    port: int
    reach: dict[str, str]
    plain: str
    plain_requests: list[str]


def self_signed(folder: Path) -> tuple[Path, Path]:
    """A certificate for 127.0.0.1 and its key, in `folder`."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = folder / "github.pem", folder / "github.key"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_file, key_file


@contextlib.contextmanager
def github(
    refs: bytes, commit: str, missing: tuple[str, ...] = (), to_plain: tuple[str, ...] = ()
) -> Generator[GitHub]:
    """GitHub's stand-in, with the files `missing` names (`install.sh`, or `<step>.sh`) not found
    at `commit`, and the paths `to_plain` names redirected to the same path over plain http."""
    files: dict[str, bytes] = {}
    # Each path `to_plain` names, and the plain http address it redirects to.
    redirects: dict[str, str] = {}

    def answers(requests: list[str], secure: bool) -> type[BaseHTTPRequestHandler]:
        class Answers(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                requests.append(self.path)
                moved = redirects.get(self.path) if secure else None
                if moved is not None:
                    self.send_response(302)
                    self.send_header("Location", moved)
                    self.end_headers()
                    return
                body = files.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write(body or b"Not Found")

            def log_message(self, format: str, *args: object) -> None:
                pass

        return Answers

    held = Path(tempfile.mkdtemp(prefix="atlas-github-"))
    cert_file, key_file = self_signed(held)
    requests: list[str] = []
    plain_requests: list[str] = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), answers(requests, secure=True))
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert_file, key_file)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    plain_server = ThreadingHTTPServer(("127.0.0.1", 0), answers(plain_requests, secure=False))
    port = server.server_address[1]
    address = f"https://127.0.0.1:{port}"
    script = (
        SCRIPT.read_text()
        .replace(GITHUB_REPOSITORY, f"{address}/repository")
        .replace(GITHUB_FILES, f"{address}/files")
    )
    reach = {"REAL_PORTS": str(port), "CURL_CA_BUNDLE": str(cert_file)}
    plain = f"http://127.0.0.1:{plain_server.server_address[1]}"
    seen = GitHub(script, requests, address, port, reach, plain, plain_requests)
    redirects.update({path: f"{plain}{path}" for path in to_plain})
    at = f"/files/{commit}/scripts"
    files["/repository.git/info/refs?service=git-upload-pack"] = refs
    files[f"{at}/install.sh"] = script.encode()
    for part in PARTS.glob("*.sh"):
        files[f"{at}/install-unix/{part.name}"] = part.read_bytes()
    for name in missing:
        del files[f"{at}/install.sh" if name == "install.sh" else f"{at}/install-unix/{name}"]
    for serving in (server, plain_server):
        threading.Thread(target=serving.serve_forever, daemon=True).start()
    try:
        yield seen
    finally:
        server.shutdown()
        plain_server.shutdown()
        shutil.rmtree(held, ignore_errors=True)
