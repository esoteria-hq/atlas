"""A restart stops engines together, then returns only after each restarted API answers."""

import socket
import subprocess
import threading
from pathlib import Path

import pytest

from atlas import paths
from infra.server import profiles
from tests.waits import HANG_GUARD


def test_restart_waits_for_each_profile_to_answer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)

    def profile_socket(name: str) -> Path:
        return Path(f"{name}.sock")

    monkeypatch.setattr(paths, "profile_socket", profile_socket)
    answered: set[str] = set()
    servers: list[threading.Thread] = []
    starting: set[str] = set()
    overlapped: list[set[str]] = []

    def serve(name: str) -> None:
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(f"{name}.sock")
            listener.listen()
            listener.settimeout(HANG_GUARD)
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                return
            with connection:
                connection.recv(4096)
                answered.add(name)
                starting.remove(name)
                connection.sendall(b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\n\r\n")

    def run(*command: str) -> None:
        if command[:2] not in {("systemctl", "start"), ("systemctl", "restart")}:
            return
        for unit in command[2:]:
            if unit.startswith("atlas-serve@"):
                name = unit.removeprefix("atlas-serve@").removesuffix(".service")
                starting.add(name)
                if len(starting) > 1:
                    overlapped.append(set(starting))
                server = threading.Thread(target=serve, args=(name,))
                servers.append(server)
                server.start()

    monkeypatch.setattr(profiles, "run", run)
    try:
        profiles.restart([profiles.Profile("sam"), profiles.Profile("kim")])
        assert answered == {"sam", "kim"}
        assert overlapped == []
    finally:
        for server in servers:
            server.join(HANG_GUARD)
            assert not server.is_alive()


def test_no_profile_to_restart_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[tuple[str, ...]] = []

    def run(*command: str) -> None:
        ran.append(command)

    monkeypatch.setattr(profiles, "run", run)

    profiles.restart([])

    assert ran == []


@pytest.mark.parametrize("failure", ["stop", "start", "readiness"])
def test_a_failed_profile_does_not_leave_the_other_profiles_stopped(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    started: set[str] = set()
    ready: set[str] = set()
    sam, kim = profiles.Profile("sam"), profiles.Profile("kim")

    def run(*command: str) -> None:
        if command[:2] == ("systemctl", "stop") and failure == "stop":
            raise subprocess.CalledProcessError(1, command)
        if command[:2] == ("systemctl", "start"):
            if sam.unit in command and failure == "start":
                raise subprocess.CalledProcessError(1, command)
            started.update(command[2:])

    def wait(profile: profiles.Profile, token: str | None = None) -> None:
        if profile == sam and failure == "readiness":
            raise profiles.ProfileError("no answer")
        ready.add(profile.name)

    monkeypatch.setattr(profiles, "run", run)
    monkeypatch.setattr(profiles, "wait_until_reachable", wait)

    with pytest.raises(
        profiles.ProfileError, match="Stopping profiles" if failure == "stop" else "sam"
    ):
        profiles.restart([sam, kim])

    assert set(kim.units) <= started
    assert "kim" in ready
