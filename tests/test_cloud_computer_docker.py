"""A self-hosted Atlas's cloud computer in Docker on the user's own computer
(`atlas cloud-computer docker`): created and set up once, set up again when this checkout's code
changes, started when stopped, and on every run given a fresh key that the engine is pointed at
once the machine answers with it. Docker is a stand-in that keeps the container's state, as
`docker` would."""

import hashlib
from collections.abc import Sequence
from itertools import pairwise

import pytest

from atlas import config, paths
from atlas.cloud_computer_docker import SetupError, run_in_docker, source_digest

GATEWAY = "172.17.0.1"
NAME = "atlas-cloud-computer"


class FakeDocker:
    def __init__(
        self,
        *,
        exists: bool = False,
        running: bool = False,
        set_up: bool = False,
        published: str = "127.0.0.1:18790",
        system: str = "degraded",
        port_taken: bool = False,
    ):
        self.exists = exists
        self.running = running
        self.published = published if exists else ""
        # The checkout's digest the machine was set up with; "" when never.
        self.set_up_with = source_digest(paths.checkout()) if set_up else ""
        self.system = system
        self.port_taken = port_taken
        self.key_hash: str | None = None
        self.calls: list[tuple[str, ...]] = []
        self.failing: str | None = None

    def __call__(self, argv: Sequence[str], stdin: bytes | None = None) -> str:
        call = tuple(argv)
        self.calls.append(call)
        if self.failing and self.failing in call:
            raise SetupError(f"docker {' '.join(call)} failed")
        match call:
            case ("inspect", "--format", _, _):
                if not self.exists:
                    raise SetupError("No such object")
                return f"{'true' if self.running else 'false'} {self.published}"
            case ("network", "inspect", "bridge", "--format", _):
                return GATEWAY
            case ("run", *_):
                self.exists = True
                self.published = dict(pairwise(call))["-p"].rsplit(":", 1)[0]
                if self.port_taken:
                    raise SetupError("port is already allocated")
                self.running = True
                return "container-id"
            case ("rm", "-f", _):
                self.exists = self.running = False
                return ""
            case ("start", _):
                self.running = True
                return ""
            case ("exec", _, "systemctl", "is-system-running"):
                # As systemctl does: its state is the words, and any state but running exits 1.
                if self.system != "running":
                    raise SetupError(f"docker exec {NAME} failed: {self.system}")
                return self.system
            case ("exec", _, "sh", "-c", "systemctl is-system-running || true"):
                return self.system
            case ("exec", _, "cat", "/etc/cloud-computer/self-hosted"):
                if not self.set_up_with:
                    raise SetupError("No such file or directory")
                return self.set_up_with
            case ("exec", "-i", _, "tee", "/etc/cloud-computer/self-hosted"):
                assert stdin is not None
                self.set_up_with = stdin.decode().strip()
                return ""
            case ("exec", _, _, "set-key-hash", key_hash):
                self.key_hash = key_hash
                return ""
            case _:
                return ""

    def did(self, *words: str) -> bool:
        return any(call[: len(words)] == words for call in self.calls)

    def installs(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if "install" in call]


def answers(_address: str, _key: str) -> bool:
    return True


def run(docker: FakeDocker, *, port: int = 18790, publish: str = "127.0.0.1") -> str:
    return run_in_docker(docker, port=port, publish=publish, answers=answers)


def saved_key() -> str:
    return paths.cloud_computer_key().read_text()


def engine_untouched() -> bool:
    return config.cloud_computer_address() is None and not paths.cloud_computer_key().exists()


def test_a_first_run_creates_sets_up_and_connects_the_engine() -> None:
    docker = FakeDocker()

    address = run(docker)

    assert address == "http://127.0.0.1:18790"
    created = dict(pairwise(next(call for call in docker.calls if call[0] == "run")))
    assert created["--restart"] == "unless-stopped", "it comes back after a reboot"
    assert created["-v"] == f"{NAME}-data:/data", "its files outlive the container"
    assert created["-p"] == "127.0.0.1:18790:8790", "published on this computer only"
    [install] = docker.installs()
    assert dict(pairwise(install))["--server"] == GATEWAY
    assert docker.set_up_with == source_digest(paths.checkout())
    assert config.cloud_computer_address() == address
    assert docker.key_hash == hashlib.sha256(saved_key().encode()).hexdigest()


def test_a_stopped_one_is_started_and_keeps_its_setup() -> None:
    docker = FakeDocker(exists=True, running=False, set_up=True)

    run(docker)

    assert docker.did("start", NAME)
    assert not docker.did("run")
    assert docker.installs() == []
    assert docker.key_hash == hashlib.sha256(saved_key().encode()).hexdigest()


def test_running_again_gives_a_new_key_and_nothing_else() -> None:
    docker = FakeDocker(exists=True, running=True, set_up=True)
    run(docker)
    first = saved_key()

    run(docker)

    assert saved_key() != first
    assert docker.key_hash == hashlib.sha256(saved_key().encode()).hexdigest()
    assert not docker.did("run") and not docker.did("start")
    assert docker.installs() == []


def test_one_whose_setup_never_finished_is_set_up() -> None:
    docker = FakeDocker(exists=True, running=True, set_up=False)

    run(docker)

    assert len(docker.installs()) == 1
    assert docker.set_up_with == source_digest(paths.checkout())


def test_one_set_up_from_older_code_is_set_up_again_from_this_checkout() -> None:
    docker = FakeDocker(exists=True, running=True, set_up=True)
    docker.set_up_with = "0" * 64

    run(docker)

    assert len(docker.installs()) == 1
    assert docker.set_up_with == source_digest(paths.checkout())


def test_another_port_and_address() -> None:
    docker = FakeDocker()

    address = run(docker, port=18801, publish="172.17.0.1")

    assert address == "http://172.17.0.1:18801"
    created = dict(pairwise(next(call for call in docker.calls if call[0] == "run")))
    assert created["-p"] == "172.17.0.1:18801:8790"


def test_a_different_port_for_an_existing_one_is_refused_and_changes_nothing() -> None:
    docker = FakeDocker(exists=True, running=True, set_up=True)

    with pytest.raises(SetupError, match="already listens on 127.0.0.1:18790"):
        run(docker, port=18801)

    assert docker.key_hash is None
    assert engine_untouched()


def test_a_taken_port_leaves_no_container_behind() -> None:
    docker = FakeDocker(port_taken=True)

    with pytest.raises(SetupError, match="is that port in use"):
        run(docker)

    assert not docker.exists
    assert engine_untouched()


def test_a_failed_setup_leaves_the_engine_as_it_was() -> None:
    docker = FakeDocker()
    docker.failing = "install"

    with pytest.raises(SetupError):
        run(docker)

    assert engine_untouched()
    assert docker.set_up_with == ""


def test_a_machine_that_doesnt_answer_its_new_key_leaves_the_engine_as_it_was(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("atlas.cloud_computer_docker.ANSWER_WAIT_S", 0)
    docker = FakeDocker(exists=True, running=True, set_up=True)

    with pytest.raises(SetupError, match="doesn't answer at http://127.0.0.1:18790"):
        run_in_docker(docker, answers=lambda _address, _key: False)

    assert engine_untouched()


def test_an_error_that_mentions_running_is_not_a_started_system(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("atlas.cloud_computer_docker.SYSTEMD_WAIT_S", 0)
    docker = FakeDocker(exists=True, running=True, set_up=True, system="container is not running")

    with pytest.raises(SetupError, match="didn't start"):
        run(docker)

    assert engine_untouched()


@pytest.mark.parametrize(
    ("publish", "port"), [("", 18790), ("127.0.0.1", 0), ("127.0.0.1", 70000), ("a b", 18790)]
)
def test_an_address_that_isnt_one_is_refused_before_docker_is_asked(
    publish: str, port: int
) -> None:
    docker = FakeDocker()

    with pytest.raises(SetupError):
        run(docker, publish=publish, port=port)

    assert docker.calls == []
    assert engine_untouched()
