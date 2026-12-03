"""The Docker image's start (scripts/docker/start.sh) and connect step (scripts/docker/connect.sh).

The first start makes the profile, its token and its Vault key as scripts/install.sh does, and
every later start keeps them. Atlas's Chrome runs when the container lets its sandbox start, and is
said to be off, with the container's own fix, when it doesn't; the engine starts either way.
Connect prints the line that points the desktop app on the user's computer at this engine. `atlas`,
`chromium` and `cloud-computer` are stand-ins on PATH that record how they were run."""

import json
import os
import signal
import stat
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.scripts.install_harness import FAKES
from tests.waits import HANG_GUARD, until

ROOT = Path(__file__).resolve().parents[2]
START = ROOT / "scripts" / "docker" / "start.sh"
CONNECT = ROOT / "scripts" / "docker" / "connect.sh"
# Debian's Chromium, the image's, in a container with Docker's default settings (measured
# 2026-12-03), and Chrome for Testing's word for the same.
SANDBOX_STOPPED = (
    "[183:183:1203/192014.747144:ERROR:content/browser/zygote_host/zygote_host_impl_linux.cc:130]"
    " No usable sandbox! If this is a Debian system, please install the chromium-sandbox package to"
    " solve this problem. If you want to live dangerously and need an immediate workaround, you can"
    " try using --no-sandbox."
)
CHROME_STOPS = (
    "[9:9:1201/000000.000000:FATAL:zygote_host_impl_linux.cc(132)] No usable sandbox! If you want"
    " to live dangerously, you can try using --no-sandbox."
)
CONTAINER_FIX = "--cap-add=SYS_ADMIN"


@dataclass
class Container:
    """A container's own files: its data volume (HOME, holding the profile ATLAS_HOME) and the
    stand-ins' records (LOG for every command, SERVED for what keeps running)."""

    root: Path
    env: dict[str, str]
    started: list[subprocess.Popen[bytes]]

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def atlas_home(self) -> Path:
        return self.data / "atlas"

    def log(self) -> list[str]:
        path = self.root / "log"
        return path.read_text().splitlines() if path.exists() else []

    def served(self) -> list[str]:
        path = self.root / "served"
        return path.read_text().splitlines() if path.exists() else []

    def engine(self) -> str:
        """The line the engine wrote once it started: its process, Vault key and arguments."""
        return next(s for s in self.served() if s.startswith("engine "))

    def start(self) -> str:
        """Stops what an earlier start left running, starts the container's command again and
        waits for its engine; what the start said."""
        self.stop()
        out = self.root / f"start-{len(self.started)}.out"
        (self.root / "served").unlink(missing_ok=True)
        with out.open("wb") as said:
            process = subprocess.Popen(
                ["bash", str(START)],
                env=self.env,
                cwd=self.data,
                stdout=said,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        self.started.append(process)
        until(
            lambda: (
                any(s.startswith("engine ") for s in self.served()) or process.poll() is not None
            )
        )
        assert any(s.startswith("engine ") for s in self.served()), out.read_text()
        return out.read_text()

    def stop(self) -> None:
        for process in self.started:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=HANG_GUARD)

    def connect(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(CONNECT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
        )

    def vault_keys(self) -> list[str]:
        lines = (self.atlas_home / "keys.env").read_text().splitlines()
        return [line.split("=", 1)[1] for line in lines if line.startswith("ATLAS_VAULT_KEY=")]


def a_program(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)


@pytest.fixture
def container(tmp_path: Path) -> Iterator[Container]:
    programs = tmp_path / "programs"
    programs.mkdir()
    (tmp_path / "data").mkdir()
    a_program(programs, "atlas", FAKES["atlas-engine"])
    (programs / "python3").symlink_to(sys.executable)
    a_program(
        programs,
        "chromium",
        'echo "chromium $*" >> "$LOG"\n[ -z "${CHROME_SAYS:-}" ] && exit 0\n'
        'echo "$CHROME_SAYS" >&2\nexit 133\n',
    )
    a_program(programs, "cloud-computer", 'echo "chrome $$ $*" >> "$SERVED"\nexec sleep 600\n')
    env = {
        "PATH": f"{programs}:/usr/bin:/bin",
        "HOME": str(tmp_path / "data"),
        "ATLAS_HOME": str(tmp_path / "data" / "atlas"),
        "LOG": str(tmp_path / "log"),
        "SERVED": str(tmp_path / "served"),
        "TMPDIR": str(tmp_path),
    }
    made = Container(tmp_path, env, [])
    yield made
    made.stop()


def test_a_first_start_makes_the_profile_its_token_and_vault_key_and_starts_the_engine(
    container: Container,
) -> None:
    container.start()

    assert f"atlas setup --address http://127.0.0.1:8700 ATLAS_HOME={container.atlas_home}" in (
        container.log()
    )
    client = json.loads((container.atlas_home / "client.json").read_text())
    assert client == {
        "server_url": "http://127.0.0.1:8700",
        "token": "made-by-setup",
        "self_hosted": True,
    }
    keys = container.atlas_home / "keys.env"
    assert stat.S_IMODE(keys.stat().st_mode) == 0o600
    [vault_key] = container.vault_keys()
    # Inside the container it listens on every address; `docker run -p` decides who reaches it.
    _, _, given_key, *command = container.engine().split(" ")
    assert given_key == vault_key
    assert command == ["serve", "--host", "0.0.0.0", "--port", "8700"]


def test_a_later_start_keeps_the_token_and_the_vault_key_byte_for_byte(
    container: Container,
) -> None:
    container.start()
    client = (container.atlas_home / "client.json").read_bytes()
    keys = (container.atlas_home / "keys.env").read_bytes()

    container.start()

    assert sum(line.startswith("atlas setup") for line in container.log()) == 1
    assert (container.atlas_home / "client.json").read_bytes() == client
    assert (container.atlas_home / "keys.env").read_bytes() == keys


def test_atlas_chrome_runs_beside_the_engine_when_its_sandbox_starts(
    container: Container,
) -> None:
    said = container.start()

    assert any(line.startswith("atlas chrome set-up --port 8791") for line in container.log())
    chrome = until(lambda: next((s for s in container.served() if s.startswith("chrome ")), None))
    assert chrome.split(" ")[2:] == [
        "serve",
        "--this-computer",
        "--data-dir",
        f"{container.atlas_home}/atlas-chrome",
        "--key-hash-file",
        f"{container.atlas_home}/atlas-chrome/key.sha256",
        "--port",
        "8791",
        "--chrome",
        str(container.root / "programs" / "chromium"),
    ]
    assert "Atlas's Chrome runs" in said
    assert not any("chrome off" in line for line in container.log())


@pytest.mark.parametrize("chrome_says", [SANDBOX_STOPPED, CHROME_STOPS])
def test_without_the_containers_setting_atlas_says_it_cant_browse_and_the_engine_still_starts(
    container: Container, chrome_says: str
) -> None:
    container.env["CHROME_SAYS"] = chrome_says

    said = container.start()

    assert container.engine()
    assert not any(line.startswith("chrome ") for line in container.served())
    log = container.log()
    assert any(line.startswith("atlas chrome off") for line in log)
    [noted] = [line for line in log if line.startswith("atlas chrome cant-start")]
    assert "its container stops Chrome's sandbox" in noted
    # The fix and the command the app copies are Docker's, never the installer's curl line.
    assert CONTAINER_FIX in noted and "docker run" in noted
    assert "install.sh" not in noted
    assert CONTAINER_FIX in said


def test_a_chrome_that_fails_for_another_reason_says_chromes_own_words(
    container: Container,
) -> None:
    container.env["CHROME_SAYS"] = (
        "chromium: error while loading shared libraries: libnss3.so: cannot open shared object"
    )

    container.start()

    [noted] = [line for line in container.log() if line.startswith("atlas chrome cant-start")]
    assert "libnss3.so" in noted
    assert "docker restart" in noted and "install.sh" not in noted


def test_a_data_folder_it_cant_write_stops_with_what_to_do(container: Container) -> None:
    container.data.chmod(0o500)
    try:
        started = subprocess.run(
            ["bash", str(START)],
            env=container.env,
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
        )
    finally:
        container.data.chmod(0o700)

    assert started.returncode != 0
    assert f"can't write {container.data}" in started.stderr
    assert "sudo chown -R 1000:1000" in started.stderr
    assert not container.served()


def test_a_profile_folder_docker_made_for_a_mount_inside_it_stops_with_what_to_do(
    container: Container,
) -> None:
    # A folder mounted inside the volume (-v ...:/data/atlas/documents) makes Docker create
    # /data/atlas as root, so the image's user can't make the profile in it.
    (container.atlas_home / "documents").mkdir(parents=True)
    container.atlas_home.chmod(0o555)
    try:
        started = subprocess.run(
            ["bash", str(START)],
            env=container.env,
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
        )
    finally:
        container.atlas_home.chmod(0o700)

    assert started.returncode != 0
    assert f"can't write {container.atlas_home}" in started.stderr
    assert "/documents" in started.stderr and "chown -R 1000:1000" in started.stderr
    assert "Traceback" not in started.stderr + started.stdout
    assert not container.served()


def test_a_user_the_container_doesnt_know_stops_with_what_to_do(container: Container) -> None:
    # `docker run --user 4321` gives a uid with no name, and the engine names its profile by it.
    a_program(
        container.root / "programs",
        "id",
        '[ "$1" = -un ] && { echo "id: cannot find name for user ID 4321" >&2; exit 1; }\n'
        'exec /usr/bin/id "$@"\n',
    )

    started = subprocess.run(
        ["bash", str(START)], env=container.env, capture_output=True, text=True, timeout=HANG_GUARD
    )

    assert started.returncode != 0
    assert "uid 1000" in started.stderr and "without --user" in started.stderr
    assert not (container.atlas_home / "client.json").exists()
    assert not container.served()


def test_connect_prints_the_line_that_points_this_computers_app_at_the_engine(
    container: Container, tmp_path: Path
) -> None:
    container.start()

    connected = container.connect()

    assert connected.returncode == 0, connected.stderr
    users_home = tmp_path / "users-computer"
    users_home.mkdir()
    paste = next(line for line in connected.stdout.splitlines() if "client.json" in line)
    subprocess.run(
        ["sh", "-c", paste], env={"HOME": str(users_home), "PATH": "/usr/bin:/bin"}, check=True
    )
    client_file = users_home / ".atlas" / "client.json"
    assert json.loads(client_file.read_text()) == {
        "server_url": "http://127.0.0.1:8700",
        "token": "made-by-setup",
        "self_hosted": True,
    }
    assert stat.S_IMODE(client_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(client_file.parent.stat().st_mode) == 0o700
    assert "HTTPS" not in connected.stdout


def test_connect_makes_an_existing_atlas_folder_and_client_file_private(
    container: Container, tmp_path: Path
) -> None:
    container.start()
    users_home = tmp_path / "users-computer"
    (users_home / ".atlas").mkdir(parents=True, mode=0o755)
    (users_home / ".atlas").chmod(0o755)
    (users_home / ".atlas" / "client.json").write_text("{}")
    (users_home / ".atlas" / "client.json").chmod(0o644)

    connected = container.connect()

    paste = next(line for line in connected.stdout.splitlines() if "client.json" in line)
    subprocess.run(
        ["sh", "-c", paste], env={"HOME": str(users_home), "PATH": "/usr/bin:/bin"}, check=True
    )
    client_file = users_home / ".atlas" / "client.json"
    assert json.loads(client_file.read_text())["token"] == "made-by-setup"
    assert stat.S_IMODE(client_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(client_file.parent.stat().st_mode) == 0o700


def test_connect_from_another_computer_names_its_address_and_says_to_keep_it_private(
    container: Container,
) -> None:
    container.start()

    connected = container.connect("--address", "http://192.168.1.20:8700")

    assert connected.returncode == 0, connected.stderr
    assert '"server_url": "http://192.168.1.20:8700"' in connected.stdout
    assert "HTTPS" in connected.stdout and "private network" in connected.stdout


def test_connect_over_https_needs_no_warning(container: Container) -> None:
    container.start()

    connected = container.connect("--address", "https://atlas.example.com/")

    assert '"server_url": "https://atlas.example.com"' in connected.stdout
    assert "private network" not in connected.stdout


@pytest.mark.parametrize(
    "address", ["192.168.1.20:8700", "http://", "http://a b:8700", "http://x'y"]
)
def test_connect_refuses_what_isnt_a_web_address(container: Container, address: str) -> None:
    container.start()

    connected = container.connect("--address", address)

    assert connected.returncode == 2
    assert "isn't a web address" in connected.stderr
    assert connected.stdout == ""


def test_connect_before_the_first_start_says_to_start_atlas_first(container: Container) -> None:
    connected = container.connect()

    assert connected.returncode == 1
    assert "start Atlas's container first" in connected.stderr
    assert connected.stdout == ""
