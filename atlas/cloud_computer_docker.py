"""A self-hosted Atlas's cloud computer in Docker on the user's own computer, with no AWS
(`atlas cloud-computer docker`). The same machine the server's broker starts on EC2: Debian with
systemd, set up from this checkout by `infra/cloud-computer/provision.sh`, as
`infra/cloud-computer/conformance/in-docker.sh` does for its checks.

The container is made and set up once (about five minutes); later runs start it if it is stopped,
and set it up again when this checkout's cloud computer code has changed since, so the machine
never runs older code than the engine that calls it. Its files live on a volume, and it comes back
after the computer restarts. Every run gives it a fresh key, checks that it answers with that key
on its published address, and only then points this profile's engine at it. Hosted Atlas's
machines are untouched: they come from the broker, never from here
(docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import secrets
import subprocess
import tarfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit

from atlas import paths
from atlas.integrations.cloud_computer_config import save_cloud_computer

NAME = "atlas-cloud-computer"
PORT = 18790
PUBLISH = "127.0.0.1"
SERVICE_PORT = 8790
# The digest of the code `provision.sh install` last finished with here: a run that stopped half
# way, or newer code, sets it up again (install is safe to repeat).
SET_UP = "/etc/cloud-computer/self-hosted"
SYSTEMD_WAIT_S = 180
# How long the service may take to answer once its new key is set: it restarts to read it.
ANSWER_WAIT_S = 60
# The longest one docker step may take: the first setup's install runs for minutes.
DOCKER_STEP_TIMEOUT_S = 3600
SOURCE_PARTS = ("cloud_computer", "infra/cloud-computer")
SKIPPED = frozenset({".venv", "__pycache__", ".pytest_cache", "node_modules"})
# What `docker` may see of this environment besides what every program sees: where its daemon and
# settings are (Docker Desktop, OrbStack and Colima each set these). None holds a key.
DOCKER_SEES = (
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_CONFIG",
    "DOCKER_CERT_PATH",
    "DOCKER_TLS_VERIFY",
)

type Docker = Callable[[Sequence[str], bytes | None], str]
type Answers = Callable[[str, str], bool]


class SetupError(RuntimeError):
    """A step that failed, said so the user knows what to do; the engine's settings are as they
    were."""


def docker_cli(argv: Sequence[str], stdin: bytes | None = None) -> str:
    """Runs `docker <argv>`; its output, or SetupError with what it printed."""
    where = {name: value for name in DOCKER_SEES if (value := os.environ.get(name))}
    try:
        done = subprocess.run(
            ["docker", *argv],
            input=stdin,
            capture_output=True,
            check=False,
            timeout=DOCKER_STEP_TIMEOUT_S,
            env={**paths.program_environment(), "HOME": str(Path.home()), **where},
        )
    except FileNotFoundError as missing:
        raise SetupError("Docker isn't installed, or `docker` isn't on PATH.") from missing
    if done.returncode != 0:
        said = done.stderr.decode(errors="replace").strip() or done.stdout.decode(errors="replace")
        raise SetupError(f"docker {' '.join(argv[:2])} failed: {said.strip()}")
    return done.stdout.decode(errors="replace").strip()


def service_answers(address: str, key: str) -> bool:
    """Whether the cloud computer's service answers `address` with `key`."""
    import httpx

    try:
        answer = httpx.get(
            f"{address}/activity", headers={"Authorization": f"Bearer {key}"}, timeout=5
        )
    except httpx.HTTPError:
        return False
    return answer.status_code == 200


def run_in_docker(
    docker: Docker = docker_cli,
    *,
    port: int = PORT,
    publish: str = PUBLISH,
    say: Callable[[str], None] = lambda _: None,
    answers: Answers = service_answers,
) -> str:
    """Makes, starts or keeps the cloud computer, gives it a new key and, once it answers with
    that key, points this profile's engine at it; the address the engine now uses. SetupError
    when a step fails, which leaves the engine's settings as they were."""
    address = _address(publish, port)
    checkout = paths.checkout()
    say("Building the cloud computer's image")
    docker(["build", "-q", "-t", NAME, str(checkout / "infra/cloud-computer/conformance")], None)
    found = _found(docker)
    if found is None:
        say("Creating the cloud computer")
        _create(docker, port, publish)
    else:
        running, published = found
        if published != f"{publish}:{port}":
            raise SetupError(
                f"The cloud computer already listens on {published or 'no address'}, not on "
                f"{publish}:{port}. Run this again with that --publish and --port, or remove it "
                f"first with `docker rm -f {NAME}` (its files stay on the volume {NAME}-data)."
            )
        if not running:
            say("Starting the cloud computer")
            docker(["start", NAME], None)
    _wait_for_systemd(docker)
    digest = source_digest(checkout)
    set_up_with = _set_up_with(docker)
    if set_up_with != digest:
        say(
            "Setting it up from this checkout (about five minutes the first time)"
            if set_up_with is None
            else "Setting it up again: this checkout's cloud computer code has changed"
        )
        _set_up(docker, checkout, digest)
    key = secrets.token_urlsafe(32)
    docker(
        [
            "exec",
            NAME,
            "/opt/cloud-computer/infra/provision.sh",
            "set-key-hash",
            hashlib.sha256(key.encode()).hexdigest(),
        ],
        None,
    )
    _wait_to_answer(answers, address, key)
    save_cloud_computer(address, key)
    return address


def _address(publish: str, port: int) -> str:
    if not 0 < port < 65536:
        raise SetupError(f"{port} isn't a port: use one from 1 to 65535.")
    address = f"http://{publish}:{port}"
    try:
        ok = bool(publish) and urlsplit(address).hostname is not None and urlsplit(address).port
    except ValueError:
        ok = False
    if not ok or any(c.isspace() or c in "/@?#" for c in publish):
        raise SetupError(f"{publish!r} isn't an address to publish on, such as 127.0.0.1.")
    return address


def _found(docker: Docker) -> tuple[bool, str] | None:
    """Whether the container runs, and the address its service is published on; None when
    there is none."""
    try:
        state = docker(
            [
                "inspect",
                "--format",
                "{{.State.Running}} {{range $p, $b := .HostConfig.PortBindings}}"
                "{{(index $b 0).HostIp}}:{{(index $b 0).HostPort}}{{end}}",
                NAME,
            ],
            None,
        )
    except SetupError:
        return None
    running, _, published = state.partition(" ")
    return running == "true", published.strip()


def _create(docker: Docker, port: int, publish: str) -> None:
    # systemd as PID 1 and nftables need a privileged container, as on conformance's.
    try:
        docker(
            [
                "run",
                "-d",
                "--name",
                NAME,
                "--restart",
                "unless-stopped",
                "--privileged",
                "--cgroupns=host",
                "-v",
                "/sys/fs/cgroup:/sys/fs/cgroup:rw",
                "-v",
                f"{NAME}-data:/data",
                "--tmpfs",
                "/run",
                "--tmpfs",
                "/run/lock",
                "-p",
                f"{publish}:{port}:{SERVICE_PORT}",
                NAME,
            ],
            None,
        )
    except SetupError as failed:
        # A container Docker made but couldn't start (its port taken) would be reused as it is.
        with contextlib.suppress(SetupError):
            docker(["rm", "-f", NAME], None)
        raise SetupError(
            f"The cloud computer couldn't start on {publish}:{port}; is that port in use? "
            f"Try another with --port. ({failed})"
        ) from failed


def _wait_for_systemd(docker: Docker) -> None:
    # A container can't load kernel modules, so systemd reads "degraded" once it is up. systemctl
    # exits 1 for every state but running, so its words are read and its status isn't.
    deadline = time.monotonic() + SYSTEMD_WAIT_S  # real clock: a timeout
    while True:
        try:
            state = docker(["exec", NAME, "sh", "-c", "systemctl is-system-running || true"], None)
        except SetupError as still:
            state = str(still)
        if state in ("running", "degraded"):
            return
        if time.monotonic() > deadline:  # real clock: a timeout
            raise SetupError(f"The cloud computer's system didn't start: {state}")
        time.sleep(1)  # noqa: TID251 - a command-line wait on Docker, not the engine's work


def _wait_to_answer(answers: Answers, address: str, key: str) -> None:
    deadline = time.monotonic() + ANSWER_WAIT_S  # real clock: a timeout
    while not answers(address, key):
        if time.monotonic() > deadline:  # real clock: a timeout
            raise SetupError(
                f"The cloud computer doesn't answer at {address}. Its logs: "
                f"`docker exec {NAME} journalctl -u cloud-computer.service -n 50`."
            )
        time.sleep(1)  # noqa: TID251 - a command-line wait on Docker, not the engine's work


def _set_up_with(docker: Docker) -> str | None:
    """The digest of the code the machine was last set up with; None when it never was."""
    try:
        return docker(["exec", NAME, "cat", SET_UP], None).strip()
    except SetupError:
        return None


def _set_up(docker: Docker, checkout: Path, digest: str) -> None:
    docker(["exec", NAME, "rm", "-rf", "/src"], None)
    docker(["exec", NAME, "mkdir", "-p", "/src"], None)
    docker(["exec", "-i", NAME, "tar", "-xf", "-", "-C", "/src"], _source(checkout))
    # Published ports' connections reach the container from the bridge's gateway, so it is the one
    # address the machine's firewall lets reach its service.
    gateway = docker(
        ["network", "inspect", "bridge", "--format", "{{(index .IPAM.Config 0).Gateway}}"], None
    )
    docker(
        [
            "exec",
            NAME,
            "/src/infra/cloud-computer/provision.sh",
            "install",
            "/src/cloud_computer",
            "--server",
            gateway,
        ],
        None,
    )
    # No release server answers here, and a machine that names one waits a minute for it at boot;
    # the firewall keeps the rule install already wrote.
    docker(["exec", NAME, "rm", "-f", "/etc/cloud-computer/server"], None)
    docker(["exec", "-i", NAME, "tee", SET_UP], digest.encode())


def _source_files(checkout: Path) -> list[Path]:
    """The files of `cloud_computer/` and `infra/cloud-computer/` the machine is set up from, as
    conformance copies them, in a fixed order."""
    return sorted(
        path
        for part in SOURCE_PARTS
        for path in (checkout / part).rglob("*")
        if path.is_file() and not SKIPPED & set(path.relative_to(checkout).parts)
    )


def source_digest(checkout: Path) -> str:
    """One digest of those files' names and contents: it changes exactly when the code does."""
    digest = hashlib.sha256()
    for path in _source_files(checkout):
        digest.update(path.relative_to(checkout).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _source(checkout: Path) -> bytes:
    """Those files as a tar."""
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for path in _source_files(checkout):
            tar.add(path, arcname=path.relative_to(checkout).as_posix(), recursive=False)
    return archive.getvalue()
