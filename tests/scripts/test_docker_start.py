"""The Docker image's start (scripts/docker/start.sh)."""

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
# Debian's Chromium in a container with Docker's default settings, and Chrome for Testing's word.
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
        return next(s for s in self.served() if s.startswith("engine "))

    def start(self) -> str:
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
    # The image's python3 is the engine's own, which reads the profile's database.
    a_program(programs, "python3", f'exec "{sys.executable}" "$@"\n')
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


def test_a_profile_sealed_with_a_key_it_lacks_gets_none_and_its_engine_says_why(
    container: Container,
) -> None:
    credentials = container.atlas_home / "credentials"
    credentials.mkdir(parents=True)
    (credentials / "conn-linear.json").write_text('{"v": 1, "sealed": "c2VhbGVk"}')
    container.env["REFUSES"] = "1"

    said = container.start()

    assert container.started[-1].wait(timeout=HANG_GUARD) == 78, said
    assert container.vault_keys() == []
    assert container.engine().split(" ")[2:] == ["", "serve", "--host", "0.0.0.0", "--port", "8700"]
    assert "run this again" not in said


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
    # A folder mounted inside the volume makes Docker create /data/atlas as root.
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
    assert "/documents" in started.stderr and "-R 1000:1000" in started.stderr
    assert "Traceback" not in started.stderr + started.stdout
    assert not container.served()


def test_a_user_the_container_doesnt_know_stops_with_what_to_do(container: Container) -> None:
    # `docker run --user 4321` gives a uid with no name.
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


def test_engine_port_environment_variable_overrides_default_port(container: Container) -> None:
    container.env["ENGINE_PORT"] = "8712"

    container.start()

    client = json.loads((container.atlas_home / "client.json").read_text())
    assert client["server_url"] == "http://127.0.0.1:8712"
    assert container.engine().split(" ")[3:] == ["serve", "--host", "0.0.0.0", "--port", "8712"]


def test_virtual_audio_sink_starts_and_exports_sink_env_for_chrome(container: Container) -> None:
    programs = container.root / "programs"
    a_program(
        programs,
        "pulseaudio",
        'echo "pulseaudio $*" >> "$LOG"\n[ "$1" = "--check" ] && exit 1\nexit 0\n',
    )
    a_program(
        programs,
        "pactl",
        'echo "pactl $*" >> "$LOG"\n[ "$1" = "list" ] && exit 0\nexit 0\n',
    )
    a_program(
        programs,
        "cloud-computer",
        'echo "audio-env PULSE_SINK=${PULSE_SINK:-} ATLAS_AUDIO_SINK=${ATLAS_AUDIO_SINK:-}" '
        '>> "$LOG"\n'
        'echo "chrome $$ $*" >> "$SERVED"\nexec sleep 600\n',
    )

    container.start()

    until(lambda: any(line.startswith("audio-env ") for line in container.log()))
    log = container.log()
    assert "pulseaudio --start --exit-idle-time=-1 --disable-shm=yes" in log
    assert "pactl load-module module-null-sink sink_name=atlas_sink" in log
    assert "audio-env PULSE_SINK=atlas_sink ATLAS_AUDIO_SINK=atlas_sink" in log


def test_virtual_audio_sink_is_idempotent_when_daemon_and_sink_exist(container: Container) -> None:
    programs = container.root / "programs"
    a_program(
        programs,
        "pulseaudio",
        'echo "pulseaudio $*" >> "$LOG"\n[ "$1" = "--check" ] && exit 0\nexit 1\n',
    )
    a_program(
        programs,
        "pactl",
        'echo "pactl $*" >> "$LOG"\n'
        'if [ "$1" = "list" ]; then echo "0\tatlas_sink\tmodule-null-sink.c"; exit 0; fi\n'
        "exit 0\n",
    )
    a_program(
        programs,
        "cloud-computer",
        'echo "audio-env PULSE_SINK=${PULSE_SINK:-} ATLAS_AUDIO_SINK=${ATLAS_AUDIO_SINK:-}" '
        '>> "$LOG"\n'
        'echo "chrome $$ $*" >> "$SERVED"\nexec sleep 600\n',
    )

    container.start()

    until(lambda: any(line.startswith("audio-env ") for line in container.log()))
    log = container.log()
    assert not any(line.startswith("pulseaudio --start") for line in log)
    assert not any(line.startswith("pactl load-module") for line in log)
    assert "audio-env PULSE_SINK=atlas_sink ATLAS_AUDIO_SINK=atlas_sink" in log


def test_virtual_audio_sink_failure_falls_back_without_blocking_startup(
    container: Container,
) -> None:
    programs = container.root / "programs"
    a_program(programs, "pulseaudio", 'echo "pulseaudio $*" >> "$LOG"\nexit 1\n')
    a_program(programs, "pactl", 'echo "pactl $*" >> "$LOG"\nexit 1\n')
    a_program(
        programs,
        "cloud-computer",
        'echo "audio-env PULSE_SINK=${PULSE_SINK:-} ATLAS_AUDIO_SINK=${ATLAS_AUDIO_SINK:-}" '
        '>> "$LOG"\n'
        'echo "chrome $$ $*" >> "$SERVED"\nexec sleep 600\n',
    )

    container.start()

    until(lambda: any(line.startswith("audio-env ") for line in container.log()))
    assert container.engine()
    assert "audio-env PULSE_SINK= ATLAS_AUDIO_SINK=" in container.log()


def test_dockerfile_includes_audio_and_media_runtime_packages_with_security_invariants() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    for package in ("chromium", "ffmpeg", "pulseaudio", "pulseaudio-utils", "yt-dlp"):
        assert package in dockerfile, package
    assert "USER atlas" in dockerfile
    assert "find / -xdev -perm /6000 -type f -exec chmod a-s {} +" in dockerfile
