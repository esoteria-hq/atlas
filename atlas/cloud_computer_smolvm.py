"""A self-hosted Atlas's cloud computer in a smolvm microVM on the user's own computer.

Runs Atlas's full cloud-computer stack (Chrome, Xvnc, openbox, bubblewrap terminal, coding jobs,
and guest nftables) inside a hardware-isolated microVM without Docker or `--privileged`
containers. Every failure raises `SetupError` and leaves the engine's settings untouched.
"""

import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import tarfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import httpx

from atlas import paths, smolvm_runtime
from atlas.integrations.cloud_computer_config import save_cloud_computer

NAME = "atlas-cloud-computer"
PORT = 18790
SERVICE_PORT = 8790
DEFAULT_IMAGE = "debian:13-slim"
DEFAULT_STORAGE_GB = 30
SMOLVM_GATEWAY = "100.96.0.1"
SET_UP = "/etc/cloud-computer/self-hosted"
ANSWER_WAIT_S = 60

SOURCE_PARTS = ("cloud_computer", "infra/cloud-computer")
SKIPPED = frozenset({".venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"})
_CHECKPOINT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_WORKLOAD_SCRIPT = (
    f"while [ ! -f {SET_UP} ] || [ ! -x /opt/cloud-computer/infra/smolvm/entrypoint.py ]; "
    "do sleep 0.2; done; "
    "exec /usr/bin/python3 /opt/cloud-computer/infra/smolvm/entrypoint.py"
)
_SMOLVM_ENV_PASSTHROUGH = ("SMOLVM_MAX_IMAGE_BYTES", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY")

type Smolvm = Callable[[Sequence[str], bytes | None], str]
type Answers = Callable[[str, str], bool]
type Say = Callable[[str], None]


class SetupError(RuntimeError):
    """Setting up or controlling the smolvm cloud computer failed; the message is user-facing."""


@dataclass(frozen=True)
class SmolvmOptions:
    """Parameters for creating or starting Atlas's smolvm cloud computer."""

    port: int = PORT
    image: str = DEFAULT_IMAGE
    storage_gb: int = DEFAULT_STORAGE_GB


@dataclass(frozen=True)
class MachineSummary:
    """Parsed subset of `smolvm machine status --json` for Atlas's cloud computer."""

    is_running: bool
    is_paused: bool
    host_port: int | None
    image: str


def _state_dir() -> Path:
    return paths.smolvm_dir() / "state"


def _checkpoints_dir() -> Path:
    return paths.smolvm_dir() / "checkpoints"


def _checkpoint_store() -> Path:
    return _checkpoints_dir() / "store"


def _checkpoint_file(checkpoint_name: str) -> Path:
    if not _CHECKPOINT_NAME_RE.fullmatch(checkpoint_name):
        raise SetupError(
            f"Invalid checkpoint name `{checkpoint_name}`: use 1 to 64 letters, digits, `.`, `_` "
            "or `-`, starting with a letter or digit."
        )
    return _checkpoints_dir() / f"{checkpoint_name}.checkpoint"


def _validate_options(options: SmolvmOptions) -> str:
    if not (1 <= options.port <= 65535):
        raise SetupError(f"Port {options.port} is out of range (1 to 65535).")
    if options.storage_gb < 10:
        raise SetupError(f"Storage size {options.storage_gb} GiB is too small; minimum is 10 GiB.")
    if not options.image.strip():
        raise SetupError("Image must not be empty.")
    return f"http://127.0.0.1:{options.port}"


def _runner_for_binary(binary: Path) -> Smolvm:
    env = paths.program_environment()
    for name in ("HOME", "PATH", *_SMOLVM_ENV_PASSTHROUGH):
        value = os.environ.get(name)
        if value:
            env[name] = value

    def _run(argv: Sequence[str], stdin: bytes | None = None) -> str:
        try:
            done = subprocess.run(
                [str(binary), *argv],
                input=stdin,
                capture_output=True,
                env=env,
                check=False,
            )
        except OSError as failed:
            raise SetupError(f"Couldn't run smolvm ({binary}): {failed}") from failed
        if done.returncode != 0:
            detail = (done.stderr or done.stdout).decode(errors="replace").strip()
            raise SetupError(detail or f"smolvm {' '.join(argv[:3])} exited {done.returncode}")
        return done.stdout.decode(errors="replace").strip()

    return _run


def _make_runner(say: Say | None) -> Smolvm:
    try:
        binary = smolvm_runtime.ensure_smolvm(say=say)
    except smolvm_runtime.SmolvmUnavailable as unavailable:
        raise SetupError(str(unavailable)) from unavailable
    return _runner_for_binary(binary)


def _make_readonly_runner() -> Smolvm | None:
    if not _state_dir().is_dir():
        return None
    binary = smolvm_runtime.find_installed_smolvm()
    if binary is None:
        return None
    return _runner_for_binary(binary)


def _service_answers(address: str, key: str) -> bool:
    try:
        response = httpx.get(
            f"{address}/activity", headers={"Authorization": f"Bearer {key}"}, timeout=5
        )
    except httpx.HTTPError:
        return False
    return response.status_code == 200


def _inspect(smolvm: Smolvm) -> MachineSummary | None:
    try:
        raw = smolvm(
            ["machine", "status", "--state-dir", str(_state_dir()), "--name", NAME, "--json"],
            None,
        )
    except SetupError:
        return None
    try:
        parsed: object = json.loads(raw)
    except ValueError as bad:
        raise SetupError(f"Unexpected output from smolvm status: {bad}") from bad
    if not isinstance(parsed, dict):
        return None
    data = cast("dict[str, object]", parsed)
    raw_state = str(data.get("state", "")).lower()
    host_port = _find_service_port(data.get("port_mappings"))
    return MachineSummary(
        is_running=raw_state == "running",
        is_paused=raw_state == "paused",
        host_port=host_port,
        image=str(data.get("image", "")),
    )


def _find_service_port(mappings: object) -> int | None:
    if not isinstance(mappings, list):
        return None
    for item in cast("list[object]", mappings):
        if not isinstance(item, dict):
            continue
        entry = cast("dict[str, object]", item)
        host = entry.get("host")
        if entry.get("guest") == SERVICE_PORT and isinstance(host, int):
            return host
    return None


def _create_machine(smolvm: Smolvm, options: SmolvmOptions) -> None:
    _state_dir().mkdir(parents=True, exist_ok=True)
    smolvm(
        [
            "machine",
            "create",
            "--state-dir",
            str(_state_dir()),
            "--name",
            NAME,
            "--image",
            options.image,
            "--storage",
            str(options.storage_gb),
            "--block-private",
            "-p",
            f"{options.port}:{SERVICE_PORT}",
            "--",
            "/bin/sh",
            "-c",
            _WORKLOAD_SCRIPT,
        ],
        None,
    )


def _start_machine(smolvm: Smolvm, *, created: bool, port: int) -> None:
    try:
        smolvm(
            ["machine", "start", "--state-dir", str(_state_dir()), "--name", NAME, "--branchable"],
            None,
        )
    except SetupError as failed:
        if created:
            with contextlib.suppress(SetupError):
                smolvm(
                    [
                        "machine",
                        "delete",
                        "--state-dir",
                        str(_state_dir()),
                        "--name",
                        NAME,
                        "--force",
                    ],
                    None,
                )
        raise SetupError(
            f"The smolvm cloud computer couldn't start on 127.0.0.1:{port}; is that port in use? "
            f"Try another with --port. ({failed})"
        ) from failed


def _exec(smolvm: Smolvm, command: Sequence[str], stdin: bytes | None = None) -> str:
    argv = ["machine", "exec", "--state-dir", str(_state_dir()), "--name", NAME]
    if stdin is not None:
        argv.append("-i")
    argv.extend(["--", *command])
    return smolvm(argv, stdin)


def _supervisor_alive(smolvm: Smolvm) -> bool:
    check_cmd = (
        '[ -r /run/cloud-computer-serve.pid ] && kill -0 "$(cat /run/cloud-computer-serve.pid)"'
    )
    try:
        _exec(smolvm, ["/bin/sh", "-c", check_cmd])
    except SetupError:
        return False
    return True


def _set_up_with(smolvm: Smolvm) -> str | None:
    try:
        return _exec(smolvm, ["cat", SET_UP]).strip()
    except SetupError:
        return None


def _provision(smolvm: Smolvm, checkout: Path, digest: str) -> None:
    _exec(smolvm, ["rm", "-rf", "/src"])
    _exec(smolvm, ["mkdir", "-p", "/src"])
    _exec(smolvm, ["tar", "-xf", "-", "-C", "/src"], _source_archive(checkout))
    _exec(
        smolvm,
        [
            "/src/infra/cloud-computer/provision.sh",
            "install",
            "/src/cloud_computer",
            "--server",
            SMOLVM_GATEWAY,
        ],
    )
    _exec(smolvm, ["rm", "-f", "/etc/cloud-computer/server"])
    _exec(smolvm, ["rm", "-rf", "/src"])
    _exec(smolvm, ["tee", SET_UP], f"{digest}\n".encode())


def _rotate_key_and_connect(
    smolvm: Smolvm,
    address: str,
    *,
    answers: Answers,
    tell: Say,
) -> str:
    key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    tell("Giving it a new key and waiting for it to answer...")
    _exec(smolvm, ["/opt/cloud-computer/infra/provision.sh", "set-key-hash", key_hash])
    _wait_to_answer(answers, address, key)
    save_cloud_computer(address, key)
    return address


def _wait_to_answer(answers: Answers, address: str, key: str) -> None:
    deadline = time.monotonic() + ANSWER_WAIT_S  # real clock: service readiness timeout
    while not answers(address, key):
        if time.monotonic() > deadline:  # real clock: service readiness timeout
            raise SetupError(
                f"The smolvm cloud computer doesn't answer at {address}. Check its logs with "
                f"`smolvm machine exec --state-dir {_state_dir()} --name {NAME} -- "
                "tail -n 50 /var/log/atlas-supervisor.log`."
            )
        time.sleep(0.5)  # noqa: TID251 - CLI polling wait for microVM readiness


def _source_files(checkout: Path) -> list[Path]:
    return sorted(
        path
        for part in SOURCE_PARTS
        for path in (checkout / part).rglob("*")
        if path.is_file() and not SKIPPED & set(path.relative_to(checkout).parts)
    )


def source_digest(checkout: Path) -> str:
    """One SHA-256 digest of `cloud_computer/` and `infra/cloud-computer/` names and contents."""
    digest = hashlib.sha256()
    for path in _source_files(checkout):
        digest.update(path.relative_to(checkout).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _tar_permissions(info: tarfile.TarInfo) -> tarfile.TarInfo:
    if info.name.endswith(".sh") or info.name.endswith("entrypoint.py"):
        info.mode = 0o755
    return info


def _source_archive(checkout: Path) -> bytes:
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for path in _source_files(checkout):
            tar.add(path, arcname=path.relative_to(checkout).as_posix(), filter=_tar_permissions)
    return archive.getvalue()


def run_in_smolvm(
    smolvm: Smolvm | None = None,
    *,
    options: SmolvmOptions | None = None,
    checkout: Path | None = None,
    answers: Answers | None = None,
    say: Say | None = None,
) -> str:
    """Create or start Atlas's smolvm cloud computer, provision it if needed, rotate its key, and
    point this profile at it once it answers. Raises `SetupError` and leaves engine settings
    untouched on any failure."""
    opts = options or SmolvmOptions()
    address = _validate_options(opts)
    tell: Say = say or (lambda _line: None)
    runner = smolvm or _make_runner(tell)
    check_answers = answers or _service_answers
    repo = checkout or paths.checkout()

    existing = _inspect(runner)
    created = False
    if existing is None:
        tell(f"Creating smolvm microVM `{NAME}` from {opts.image} ({opts.storage_gb} GiB)...")
        _create_machine(runner, opts)
        created = True
        _start_machine(runner, created=True, port=opts.port)
    else:
        if existing.host_port is not None and existing.host_port != opts.port:
            raise SetupError(
                f"Atlas's smolvm cloud computer already listens on 127.0.0.1:{existing.host_port}. "
                f"Remove it first (`atlas cloud-computer smolvm remove`) to use port {opts.port}."
            )
        if existing.is_paused:
            tell("Resuming the paused smolvm cloud computer...")
            runner(["machine", "resume", "--state-dir", str(_state_dir()), "--name", NAME], None)
        elif not existing.is_running:
            tell("Starting Atlas's smolvm cloud computer...")
            _start_machine(runner, created=False, port=opts.port)

    digest = source_digest(repo)
    provisioned_now = _set_up_with(runner) != digest
    if provisioned_now:
        tell("Setting up Atlas inside the smolvm microVM (about two minutes the first time)...")
        _provision(runner, repo, digest)
        if not created:
            tell("Restarting the smolvm cloud computer so it runs the new code...")
            runner(["machine", "stop", "--state-dir", str(_state_dir()), "--name", NAME], None)
            _start_machine(runner, created=False, port=opts.port)
    elif existing is not None and existing.is_running and not _supervisor_alive(runner):
        tell("Restarting the smolvm cloud computer because its service stopped...")
        runner(["machine", "stop", "--state-dir", str(_state_dir()), "--name", NAME], None)
        _start_machine(runner, created=False, port=opts.port)

    return _rotate_key_and_connect(runner, address, answers=check_answers, tell=tell)


def smolvm_status(smolvm: Smolvm | None = None) -> MachineSummary | None:
    """Current summary of Atlas's smolvm cloud computer, or None if not created yet."""
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        return None
    return _inspect(runner)


def smolvm_stop(smolvm: Smolvm | None = None) -> None:
    """Stop Atlas's running smolvm cloud computer cleanly."""
    runner = smolvm or _make_runner(None)
    runner(["machine", "stop", "--state-dir", str(_state_dir()), "--name", NAME], None)


def smolvm_pause(smolvm: Smolvm | None = None) -> None:
    """Save RAM and disk durably and stop the smolvm cloud computer at its current boundary."""
    runner = smolvm or _make_runner(None)
    runner(["machine", "pause", "--state-dir", str(_state_dir()), "--name", NAME], None)


def smolvm_resume(smolvm: Smolvm | None = None) -> None:
    """Resume a paused smolvm cloud computer."""
    runner = smolvm or _make_runner(None)
    runner(["machine", "resume", "--state-dir", str(_state_dir()), "--name", NAME], None)


def smolvm_checkpoint(
    checkpoint_name: str, smolvm: Smolvm | None = None, *, say: Say | None = None
) -> Path:
    """Save an incremental checkpoint of the running smolvm cloud computer."""
    output = _checkpoint_file(checkpoint_name)
    runner = smolvm or _make_runner(say)
    _checkpoint_store().mkdir(parents=True, exist_ok=True)
    runner(
        [
            "machine",
            "checkpoint",
            "--state-dir",
            str(_state_dir()),
            "--name",
            NAME,
            "--store",
            str(_checkpoint_store()),
            "-o",
            str(output),
        ],
        None,
    )
    return output


def smolvm_rewind(
    checkpoint_name: str,
    smolvm: Smolvm | None = None,
    *,
    port: int = PORT,
    answers: Answers | None = None,
    say: Say | None = None,
) -> str:
    """Rewind Atlas's smolvm cloud computer to a named checkpoint, rotate its key, and reconnect."""
    checkpoint = _checkpoint_file(checkpoint_name)
    address = _validate_options(SmolvmOptions(port=port))
    if not checkpoint.exists():
        raise SetupError(f"Checkpoint `{checkpoint_name}` does not exist at {checkpoint}.")
    tell: Say = say or (lambda _line: None)
    runner = smolvm or _make_runner(tell)
    check_answers = answers or _service_answers

    existing = _inspect(runner)
    if existing is not None:
        if existing.is_running:
            runner(["machine", "stop", "--state-dir", str(_state_dir()), "--name", NAME], None)
        runner(
            ["machine", "delete", "--state-dir", str(_state_dir()), "--name", NAME, "--force"],
            None,
        )

    tell(f"Restoring smolvm cloud computer from checkpoint `{checkpoint_name}`...")
    runner(
        [
            "machine",
            "create",
            "--state-dir",
            str(_state_dir()),
            "--from",
            str(checkpoint),
            "--keep-identity",
            "--name",
            NAME,
            "--block-private",
            "-p",
            f"{port}:{SERVICE_PORT}",
        ],
        None,
    )
    _start_machine(runner, created=True, port=port)
    return _rotate_key_and_connect(runner, address, answers=check_answers, tell=tell)


def smolvm_remove(smolvm: Smolvm | None = None) -> None:
    """Stop (if running) and delete Atlas's smolvm cloud computer."""
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        return
    existing = _inspect(runner)
    if existing is None:
        return
    if existing.is_running:
        with contextlib.suppress(SetupError):
            runner(["machine", "stop", "--state-dir", str(_state_dir()), "--name", NAME], None)
    runner(
        ["machine", "delete", "--state-dir", str(_state_dir()), "--name", NAME, "--force"],
        None,
    )
