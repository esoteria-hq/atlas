"""scripts/install.sh installs a Self-hosted Atlas from a pasted line, run as `curl … | bash` runs
it: the script on stdin. The code comes from a local repository; uv, the engine (`atlas`),
launchctl, systemctl, curl, uname, unzip and an installed Chrome are stand-ins on PATH that record
how they were run, and the services' files are read for what they would start."""

import base64
import json
import os
import plistlib
import shlex
import stat
import subprocess
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest
from pydantic import SecretStr

from atlas.store import model_keys
from atlas.store.db import connect
from tests.waits import HANG_GUARD

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install.sh"
MAC_LABEL = "ai.esoteria.atlas.engine"
CHROME_LABEL = "ai.esoteria.atlas.chrome"
CHROME_NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
CHROME_FOR_TESTING = (
    "https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.88/linux64/"
    "chrome-linux64.zip"
)

FAKES = {
    # `uv sync` makes the environment: an `atlas` stand-in and a Python that reads client.json,
    # or in cloud_computer/ the service's `cloud-computer`.
    "uv": f"""[ -n "${{FAIL_UV:-}}" ] && exit 1
mkdir -p .venv/bin
if [ "${{PWD##*/}}" = cloud_computer ]; then
  echo "uv $* in cloud_computer" >> "$LOG"
  printf '#!/bin/sh\n' > .venv/bin/cloud-computer
  chmod +x .venv/bin/cloud-computer
  exit 0
fi
echo "uv $*" >> "$LOG"
ln -sf {sys.executable} .venv/bin/python
cp "$FAKES/atlas-engine" .venv/bin/atlas
""",
    "atlas-engine": """echo "atlas $* ATLAS_HOME=$ATLAS_HOME" >> "$LOG"
if [ "$1" = setup ]; then
  printf '{"server_url": "%s", "token": "made-by-setup", "self_hosted": true}' "$3" \\
    > "$ATLAS_HOME/client.json"
  echo hash > "$ATLAS_HOME/token.sha256"
fi
# `atlas chrome set-up` makes Atlas's Chrome's key once and writes its hash and the config line.
if [ "$1" = chrome ] && [ "$2" = set-up ]; then
  mkdir -p "$ATLAS_HOME/credentials" "$ATLAS_HOME/atlas-chrome"
  key="$ATLAS_HOME/credentials/atlas-chrome.key"
  [ -f "$key" ] || od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$key"
  { printf 'the hash of '; cat "$key"; } > "$ATLAS_HOME/atlas-chrome/key.sha256"
  echo "atlas_chrome: http://127.0.0.1:$4" > "$ATLAS_HOME/config.yaml"
fi
""",
    # launchd as it behaves: a booted-out job keeps exiting for a while and only then leaves the
    # domain, and until it has left, the label can't be bootstrapped again.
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
    "systemctl": 'echo "systemctl $*" >> "$LOG"\n',
    "journalctl": "",
    "xcode-select": "echo /Library/Developer/CommandLineTools\n",
    "docker": 'echo "docker $*" >> "$LOG"\n',
    # The engine answers /health with 200 when given the token client.json holds, and Atlas's
    # Chrome answers /activity with 401 to a caller without its key. A download (`-o`) is
    # written down and gets a file that isn't what was asked for.
    "curl": """while [ $# -gt 0 ]; do
  case "$1" in
    -o) out=$2; shift ;;
    http*) url=$1 ;;
    *made-by-setup*|*kept-token*) authorized=yes ;;
  esac
  shift
done
if [ "${out:-/dev/null}" != /dev/null ]; then
  echo "download $url" >> "$LOG"
  echo "not chrome" > "$out"
  exit 0
fi
[ -n "${authorized:-}" ] && printf 200 || printf 401
""",
    "unzip": 'echo "unzip $*" >> "$LOG"\n',
    "google-chrome": "",
    "uname": '[ "$1" = -s ] && echo "$FAKE_OS" || echo x86_64\n',
}


@dataclass
class Computer:
    home: Path
    source: Path
    env: dict[str, str]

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
    def keys(self) -> Path:
        return self.atlas_home / "keys.env"

    def vault_keys(self) -> list[str]:
        """Each ATLAS_VAULT_KEY the profile's key file holds, in order."""
        lines = self.keys.read_text().splitlines()
        return [line.split("=", 1)[1] for line in lines if line.startswith("ATLAS_VAULT_KEY=")]

    def log(self) -> list[str]:
        path = Path(self.env["LOG"])
        return path.read_text().splitlines() if path.exists() else []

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
        env = self.env if path is None else {**self.env, "PATH": path}
        return subprocess.run(
            ["bash", "-s", "--", *flags],
            input=SCRIPT.read_text(),
            env=env,
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=self.home,
        )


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
    for name, body in FAKES.items():
        (fakes / name).write_text("#!/bin/bash\n" + body)
        (fakes / name).chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{fakes}:/usr/bin:/bin",
        "LOG": str(tmp_path / "log"),
        "FAKES": str(fakes),
        "LAUNCHD": str(tmp_path / "launchd"),
        "FAKE_OS": os_name,
        "ATLAS_INSTALL_UV": str(fakes / "uv"),
        "LANG": "C.UTF-8",
    }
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


def test_a_first_install_sets_up_a_self_hosted_profile_and_starts_its_engine(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert all("\t" in line for line in installed.stdout.splitlines()), installed.stdout
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == git(
        linux.source, "rev-parse", "HEAD"
    )
    assert "uv sync --locked --no-dev --extra claude" in linux.log()
    assert f"atlas setup --address http://127.0.0.1:8700 ATLAS_HOME={linux.atlas_home}" in (
        linux.log()
    )
    client = json.loads((linux.atlas_home / "client.json").read_text())
    assert client["self_hosted"] is True
    assert "systemctl --user enable atlas.service" in linux.log()
    assert "systemctl --user restart atlas.service" in linux.log()
    assert any("Settings › Model" in line for line in installed.stdout.splitlines())


def test_the_linux_unit_runs_atlas_serve_on_loopback_and_restarts_it(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0

    unit = unit_lines(linux)
    assert shlex.split(unit["ExecStart"][0]) == [
        str(linux.atlas),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8700",
    ]
    assert f'"ATLAS_HOME={linux.atlas_home}"' in unit["Environment"]
    assert unit["Restart"] == ["always"]
    assert unit["WantedBy"] == ["default.target"]


def test_the_mac_launch_agent_runs_atlas_serve_at_login_and_keeps_it_alive(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    installed = mac.install("--from", str(mac.source), "--no-app", "--port", "8711")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    plist_path = mac.home / "Library" / "LaunchAgents" / "ai.esoteria.atlas.engine.plist"
    agent = plistlib.loads(plist_path.read_bytes())
    assert agent["ProgramArguments"][0] == "/bin/sh"
    assert agent["ProgramArguments"][-6:] == [
        str(mac.atlas),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8711",
    ]
    assert agent["EnvironmentVariables"]["ATLAS_HOME"] == str(mac.atlas_home)
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] is True
    assert f"launchctl bootstrap gui/{os.getuid()} {plist_path}" in mac.log()
    assert not any(line.startswith("systemctl") for line in mac.log())


def test_running_it_again_updates_the_code_and_keeps_the_data(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--port", "8722").returncode == 0
    (linux.atlas_home / "atlas.db").write_text("the user's work")
    client_before = (linux.atlas_home / "client.json").read_text()
    newer = commit(linux.source, "second")

    updated = linux.install()

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == newer
    assert (linux.atlas_home / "atlas.db").read_text() == "the user's work"
    assert (linux.atlas_home / "client.json").read_text() == client_before
    assert [line for line in linux.log() if line.startswith("atlas setup")] == [
        f"atlas setup --address http://127.0.0.1:8722 ATLAS_HOME={linux.atlas_home}"
    ]
    assert linux.log().count("uv sync --locked --no-dev --extra claude") == 2
    assert linux.log().count("systemctl --user restart atlas.service") == 2
    assert shlex.split(unit_lines(linux)["ExecStart"][0])[-1] == "8722"


def test_running_it_again_on_a_mac_while_the_engine_runs_starts_it_again(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    assert mac.mac_engine() == "running"

    updated = mac.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert mac.mac_engine() == "running"
    assert [line for line in mac.log() if line.endswith(f"{MAC_LABEL}.plist")] == [
        f"launchctl bootstrap gui/{os.getuid()} {mac.home}/Library/LaunchAgents/{MAC_LABEL}.plist"
    ] * 2


def test_a_profile_that_already_exists_is_left_alone(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    kept = {
        "client.json": json.dumps(
            {"server_url": "http://127.0.0.1:8700", "token": "kept-token", "self_hosted": True}
        ),
        "token.sha256": "kept hash\n",
        "atlas.db": "the user's work",
    }
    for name, body in kept.items():
        (linux.atlas_home / name).write_text(body)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert {name: (linux.atlas_home / name).read_text() for name in kept} == kept
    assert not any(line.startswith("atlas setup") for line in linux.log())


def test_a_first_install_makes_the_vault_key_the_linux_engine_is_given(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0

    [key] = linux.vault_keys()
    assert len(base64.urlsafe_b64decode(key)) == 32
    assert stat.S_IMODE(linux.keys.stat().st_mode) == 0o600
    assert unit_lines(linux)["EnvironmentFile"] == [str(linux.keys)]


def launch_agent(mac: Computer) -> dict[str, object]:
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    return plistlib.loads(plist.read_bytes())


def start_as_launchd_does(mac: Computer) -> tuple[int, list[str]]:
    """Starts the launch agent's program as launchd would, with its environment and folder, the
    engine a stand-in that writes down its process id, the Vault key it was given and its
    arguments: the launcher's process id, and what the engine wrote."""
    said = mac.home / "engine-said"
    mac.atlas.write_text(
        '#!/bin/sh\nprintf "%s\\n%s\\n%s\\n" "$$" "${ATLAS_VAULT_KEY:-}" "$*" > "$SAID"\n'
    )
    agent = launch_agent(mac)
    environment = cast(dict[str, str], agent["EnvironmentVariables"])
    started = subprocess.Popen(
        cast(list[str], agent["ProgramArguments"]),
        env={**environment, "SAID": str(said)},
        cwd=cast(str, agent["WorkingDirectory"]),
    )
    assert started.wait(timeout=HANG_GUARD) == 0
    return started.pid, said.read_text().splitlines()


def test_a_first_install_on_a_mac_gives_the_engine_the_vault_key_from_the_key_file(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    [key] = mac.vault_keys()
    assert stat.S_IMODE(mac.keys.stat().st_mode) == 0o600
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    assert "ATLAS_VAULT_KEY" not in plist.read_text()
    assert key not in plist.read_text()
    launcher, (engine, given, arguments) = start_as_launchd_does(mac)
    assert given == key
    # The engine replaces the launcher, so launchd's own process is the engine it stops.
    assert int(engine) == launcher
    assert arguments == "serve --host 127.0.0.1 --port 8700"


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_running_it_again_keeps_the_vault_key_byte_for_byte(tmp_path: Path, os_name: str) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    made = machine.keys.read_bytes()
    commit(machine.source, "second")

    assert machine.install("--no-app").returncode == 0

    assert machine.keys.read_bytes() == made
    if os_name == "Darwin":
        _, (_, given, _) = start_as_launchd_does(machine)
        assert [given] == machine.vault_keys()


def test_an_existing_profiles_vault_key_is_untouched(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    kept = (
        "TAVILY_API_KEY=the-users-own\nATLAS_VAULT_KEY="
        + base64.urlsafe_b64encode(bytes(range(32))).decode()
        + "\n"
    )
    linux.keys.write_text(kept)
    (linux.atlas_home / "token.sha256").write_text("kept hash\n")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert linux.keys.read_text() == kept


def test_an_existing_profile_with_no_vault_key_gets_one_and_keeps_its_other_keys(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    linux.keys.write_text("TAVILY_API_KEY=the-users-own")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert linux.keys.read_text().splitlines()[0] == "TAVILY_API_KEY=the-users-own"
    [key] = linux.vault_keys()
    assert len(base64.urlsafe_b64decode(key)) == 32


def test_the_vault_key_it_makes_seals_and_opens_the_users_model_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    [key] = linux.vault_keys()
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)
    made_up = SecretStr("sk-a-made-up-key-for-the-vault-0123456789")

    with closing(connect()) as database:
        model_keys.save(database, "openai", "gpt-6-luna", made_up, now=1_800_000_000.0)
        opened = model_keys.opened(database)

    assert opened is not None
    assert opened.key.get_secret_value() == made_up.get_secret_value()


def test_a_profile_with_a_token_and_no_client_file_keeps_its_token(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    (linux.atlas_home / "token.sha256").write_text("a developer's token\n")

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (linux.atlas_home / "token.sha256").read_text() == "a developer's token\n"
    assert not (linux.atlas_home / "client.json").exists()
    assert "atlas setup --address" in installed.stdout


def test_a_missing_tool_is_named_and_nothing_is_installed(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    tools = tmp_path / "tools-without-git"
    tools.mkdir()
    for folder in (Path("/usr/bin"), Path("/bin")):
        for program in folder.iterdir():
            if program.name != "git" and not (tools / program.name).exists():
                (tools / program.name).symlink_to(program)

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=f"{linux.env['FAKES']}:{tools}"
    )

    assert installed.returncode == 3
    kind, code, words = installed.stdout.splitlines()[-1].split("\t")
    assert (kind, code) == ("failed", "3")
    assert "git" in words and "apt install" in words
    assert not linux.install_dir.exists()
    assert linux.log() == []


def test_packages_that_dont_install_stop_before_the_service(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FAIL_UV"] = "1"
    retried = linux.install()

    assert retried.returncode == 7
    assert "packages" in retried.stderr
    assert linux.log().count("systemctl --user restart atlas.service") == 1


def test_uninstall_removes_the_service_and_code_and_keeps_the_data(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert "systemctl --user disable --now atlas.service" in linux.log()
    assert not (linux.home / ".config" / "systemd" / "user" / "atlas.service").exists()
    assert not linux.install_dir.exists()
    assert (linux.atlas_home / "client.json").exists()
    assert linux.keys.exists()
    assert str(linux.atlas_home) in removed.stdout


def test_uninstall_with_remove_data_deletes_the_profile_too(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    removed = mac.install("--uninstall", "--remove-data")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert f"launchctl bootout gui/{os.getuid()}/ai.esoteria.atlas.engine" in mac.log()
    assert not (mac.home / "Library" / "LaunchAgents" / "ai.esoteria.atlas.engine.plist").exists()
    assert not mac.install_dir.exists()
    assert not mac.atlas_home.exists()


def test_remove_data_without_uninstall_is_refused(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    refused = linux.install("--remove-data")

    assert refused.returncode == 2
    assert linux.log() == []


def chrome_service_arguments(computer: Computer, *chrome: str) -> list[str]:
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
        *chrome,
    ]


def chrome_launch_agent(mac: Computer) -> Path:
    return mac.home / "Library" / "LaunchAgents" / f"{CHROME_LABEL}.plist"


def chrome_unit(linux: Computer) -> Path:
    return linux.home / ".config" / "systemd" / "user" / "atlas-chrome.service"


def path_with_no_chrome(computer: Computer, tmp_path: Path) -> str:
    """A PATH like the stand-ins' own with no Chrome or Chromium on it, the host's included."""
    (Path(computer.env["FAKES"]) / "google-chrome").unlink()
    tools = tmp_path / "tools-without-chrome"
    tools.mkdir()
    for folder in (Path("/usr/bin"), Path("/bin")):
        for program in folder.iterdir():
            if program.name not in CHROME_NAMES and not (tools / program.name).exists():
                (tools / program.name).symlink_to(program)
    return f"{computer.env['FAKES']}:{tools}"


def test_a_fresh_install_starts_atlas_chrome_before_the_engine(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["DISPLAY"] = ":1"

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert "uv sync --locked --no-dev in cloud_computer" in linux.log()
    assert f"atlas chrome set-up --port 8791 ATLAS_HOME={linux.atlas_home}" in linux.log()
    unit = unit_lines(linux, "atlas-chrome.service")
    assert shlex.split(unit["ExecStart"][0]) == chrome_service_arguments(linux)
    assert unit["Restart"] == ["always"]
    assert unit["Before"] == ["atlas.service"]
    assert unit["WantedBy"] == ["default.target"]
    assert '"DISPLAY=:1"' in unit["Environment"]
    log = linux.log()
    assert "systemctl --user enable atlas-chrome.service" in log
    assert log.index("systemctl --user restart atlas-chrome.service") < log.index(
        "systemctl --user restart atlas.service"
    )
    assert not any(line.startswith("download") for line in log)


def test_the_mac_launch_agent_for_atlas_chrome_runs_it_at_login_before_the_engine(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    installed = mac.install("--from", str(mac.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    agent = plistlib.loads(chrome_launch_agent(mac).read_bytes())
    assert agent["Label"] == CHROME_LABEL
    assert agent["ProgramArguments"] == chrome_service_arguments(mac)
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] is True
    assert agent["StandardErrorPath"] == str(mac.home / "Library" / "Logs" / "Atlas" / "chrome.log")
    bootstraps = [line for line in mac.log() if line.startswith("launchctl bootstrap")]
    assert bootstraps == [
        f"launchctl bootstrap gui/{os.getuid()} {chrome_launch_agent(mac)}",
        f"launchctl bootstrap gui/{os.getuid()} {mac.home}/Library/LaunchAgents/{MAC_LABEL}.plist",
    ]


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_running_it_again_keeps_atlas_chromes_sign_ins_and_key_and_restarts_it(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    cookies = machine.atlas_home / "atlas-chrome" / "Default" / "Cookies"
    cookies.parent.mkdir(parents=True)
    cookies.write_bytes(b"SQLite format 3\x00 a stand-in for the user's sign-ins")
    key = machine.atlas_home / "credentials" / "atlas-chrome.key"
    key_before, hash_before = key.read_bytes(), (cookies.parents[1] / "key.sha256").read_bytes()
    commit(machine.source, "second")

    updated = machine.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert cookies.read_bytes() == b"SQLite format 3\x00 a stand-in for the user's sign-ins"
    assert key.read_bytes() == key_before
    assert (cookies.parents[1] / "key.sha256").read_bytes() == hash_before
    if os_name == "Linux":
        assert machine.log().count("systemctl --user restart atlas-chrome.service") == 2
    else:
        bootstrap = f"launchctl bootstrap gui/{os.getuid()} {chrome_launch_agent(machine)}"
        assert machine.log().count(bootstrap) == 2
        chrome_job = subprocess.run(
            [f"{machine.env['FAKES']}/launchctl", "print", f"gui/{os.getuid()}/{CHROME_LABEL}"],
            env=machine.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=HANG_GUARD,
        )
        assert chrome_job.stdout.strip() == "state = running"


def test_no_browser_sets_up_none_of_atlas_chrome_and_is_remembered(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--no-browser")
    updated = linux.install()

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert not chrome_unit(linux).exists()
    assert not (linux.atlas_home / "atlas-chrome").exists()
    assert not any("cloud_computer" in line or "chrome" in line for line in linux.log())
    assert linux.log().count("systemctl --user restart atlas.service") == 2


def test_no_browser_after_a_browser_stops_and_removes_its_service(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    updated = linux.install("--no-browser")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert "systemctl --user disable --now atlas-chrome.service" in linux.log()
    assert not chrome_unit(linux).exists()
    assert (linux.atlas_home / "atlas-chrome" / "key.sha256").exists()


def test_uninstall_removes_atlas_chromes_service_and_keeps_its_profile(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert "systemctl --user disable --now atlas-chrome.service" in linux.log()
    assert not chrome_unit(linux).exists()
    assert (linux.atlas_home / "atlas-chrome" / "key.sha256").exists()


def test_uninstall_on_a_mac_with_remove_data_removes_atlas_chrome_and_its_profile(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    removed = mac.install("--uninstall", "--remove-data")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert f"launchctl bootout gui/{os.getuid()}/{CHROME_LABEL}" in mac.log()
    assert not chrome_launch_agent(mac).exists()
    assert not mac.atlas_home.exists()


def test_a_downloaded_chrome_that_isnt_the_pinned_one_fails_with_10_and_keeps_nothing(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1].split("\t")[:2] == ["failed", "10"]
    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert not any(line.startswith("unzip") for line in linux.log())
    assert not (linux.install_dir / "chrome").exists()
    assert not chrome_unit(linux).exists()
    assert not any(line.startswith("atlas chrome") for line in linux.log())
    assert "systemctl --user restart atlas.service" in linux.log()


def test_on_linux_with_no_unzip_chrome_is_still_fetched_and_checked(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    path = path_with_no_chrome(linux, tmp_path)
    (Path(linux.env["FAKES"]) / "unzip").unlink()
    (tmp_path / "tools-without-chrome" / "unzip").unlink(missing_ok=True)

    installed = linux.install("--from", str(linux.source), "--machine", path=path)

    assert "needs unzip" not in installed.stdout
    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert installed.returncode == 10, installed.stdout + installed.stderr


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_an_installed_chrome_is_used_without_a_download(tmp_path: Path, os_name: str) -> None:
    machine = computer(tmp_path, os_name)

    installed = machine.install("--from", str(machine.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any(line.startswith("download") for line in machine.log())
    assert not (machine.install_dir / "chrome").exists()
    if os_name == "Linux":
        service = shlex.split(unit_lines(machine, "atlas-chrome.service")["ExecStart"][0])
        assert "DISPLAY" not in chrome_unit(machine).read_text()
    else:
        service = plistlib.loads(chrome_launch_agent(machine).read_bytes())["ProgramArguments"]
    assert service == chrome_service_arguments(machine)


def test_a_chrome_fetched_and_checked_before_is_used_again_and_named_to_the_service(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    fetched = linux.install_dir / "chrome" / "158.0.8127.88" / "chrome-linux64" / "chrome"
    fetched.parent.mkdir(parents=True)
    fetched.write_text("#!/bin/sh\n")
    fetched.chmod(0o755)

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any(line.startswith("download") for line in linux.log())
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux, "--chrome", str(fetched))
