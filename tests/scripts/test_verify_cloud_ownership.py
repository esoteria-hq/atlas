"""The real cloud verification entry point refuses competing profiles before recovery starts."""

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import pytest

from atlas import paths
from atlas.api.auth import save_token
from atlas.paths import skill_admissions_file as home_skill_admissions
from tests.waits import HANG_GUARD


def _port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _healthy(process: subprocess.Popen[str], port: int) -> bool:
    # Long enough that only a hang fails it: an engine starting on CI's two CPUs beside the
    # test workers took over 20 seconds (2026-10-30). One refused exits, so it ends sooner.
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            response = httpx.get(
                f"http://127.0.0.1:{port}/health",
                headers={"Authorization": "Bearer dev"},
                timeout=HANG_GUARD,
            )
            if response.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    return False


def _profile(home: Path, migrated_database: Path, skill_admissions: Path) -> None:
    """The profile `atlas migrate` and `atlas token set` leave at `home` (its database migrated,
    `dev` its token's hash), made in this process: each command started the whole engine, four
    seconds apiece (`tests/test_cli.py` tests them). It keeps the bundled skills' scan results the
    suite's engines keep, as a profile that ran before does: scanning them again took a starting
    engine ten seconds."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("ATLAS_HOME", str(home))
        paths.database().parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(migrated_database, paths.database())
        save_token("dev")
        if skill_admissions.is_file():
            shutil.copyfile(skill_admissions, home_skill_admissions())


def _start_engine(
    root: Path, binding: Path, home: Path, log_path: Path
) -> tuple[subprocess.Popen[str], int]:
    environment = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    environment["ATLAS_HOME"] = str(home)
    with log_path.open("w") as log:
        port = _port()
        process = subprocess.Popen(
            [
                sys.executable,
                str(root / ".claude/skills/verify-atlas/cloud-engine.py"),
                "--port",
                str(port),
                "--binding",
                str(binding),
            ],
            cwd=root,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
    return process, port


def _stop_engine(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=HANG_GUARD)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=HANG_GUARD)


@pytest.mark.skipif(os.name != "posix", reason="Cloud verification uses Unix ownership locks")
def test_only_one_live_verification_profile_can_own_a_cloud_computer(
    tmp_path: Path, migrated_database: Path, skill_admissions: Path
) -> None:
    root = Path(__file__).resolve().parents[2]
    runs = root / ".verify"
    runs.mkdir(exist_ok=True)
    other = tmp_path / "other-checkout"
    script = Path(".claude/skills/verify-atlas/cloud-engine.py")
    (other / script).parent.mkdir(parents=True)
    shutil.copy2(root / script, other / script)
    (other / ".verify").mkdir()
    key = os.urandom(32).hex()
    binding = tmp_path / "binding.json"
    binding.write_text(
        json.dumps(
            {
                "key": key,
                "address": "http://127.0.0.1:9",
                "broker_socket": str(tmp_path / "absent.sock"),
            }
        )
    )
    binding.chmod(0o600)
    processes: list[subprocess.Popen[str]] = []
    with ExitStack() as folders:
        try:
            for attempt in range(3):
                if attempt == 2:
                    _stop_engine(processes[0])
                checkout = other if attempt == 1 else root
                folder = folders.enter_context(
                    tempfile.TemporaryDirectory(prefix="ownership-test-", dir=checkout / ".verify")
                )
                home = Path(folder) / "home"
                home.mkdir()
                log = tmp_path / f"engine-{attempt}.log"
                _profile(home, migrated_database, skill_admissions)
                process, port = _start_engine(checkout, binding, home, log)
                processes.append(process)
                healthy = _healthy(process, port)
                if attempt == 1:
                    assert not healthy and process.poll() not in (None, 0)
                    assert "already owned by another verification run" in log.read_text()
                else:
                    assert healthy, log.read_text()
        finally:
            for process in processes:
                _stop_engine(process)
            lock = Path(tempfile.gettempdir()) / f"atlas-verify-cloud-ownership-{os.getuid()}"
            (lock / f"{hashlib.sha256(key.encode()).hexdigest()}.lock").unlink(missing_ok=True)
