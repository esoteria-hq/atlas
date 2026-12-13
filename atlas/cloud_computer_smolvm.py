"""A self-hosted Atlas's cloud computer in a smolvm microVM on the user's own computer.

Runs Atlas's full cloud-computer stack (Chrome, Xvnc, openbox, bubblewrap terminal, coding jobs,
and guest nftables) inside a hardware-isolated microVM without Docker or `--privileged`
containers. Every failure raises `SetupError` and leaves the engine's settings untouched.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import socket
import subprocess
import tarfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

import httpx

from atlas import paths, smolvm_runtime
from atlas.integrations.cloud_computer_config import save_cloud_computer

NAME = "atlas-cloud-computer"
PORT = 18790
SERVICE_PORT = 8790
DEFAULT_IMAGE = "debian:13-slim"
DEFAULT_STORAGE_GB = 30
MIN_STORAGE_GB = 20
SMOLVM_GATEWAY = "100.96.0.1"
SET_UP = "/etc/cloud-computer/self-hosted"
ANSWER_WAIT_S = 60
SMOLVM_STEP_TIMEOUT_S = 1800

SOURCE_PARTS = ("cloud_computer", "infra/cloud-computer")
SKIPPED = frozenset({".venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"})
_CHECKPOINT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_WORKLOAD_SCRIPT = (
    f"while [ ! -f {SET_UP} ] || [ ! -x /opt/cloud-computer/infra/smolvm/entrypoint.py ]; "
    "do sleep 0.2; done; "
    "exec /usr/bin/python3 /opt/cloud-computer/infra/smolvm/entrypoint.py"
)
_SMOLVM_ENV_PASSTHROUGH = (
    "SMOLVM_MAX_IMAGE_BYTES",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "ALL_PROXY",
    "all_proxy",
    "SSL_CERT_FILE",
    "XDG_RUNTIME_DIR",
)

type Smolvm = Callable[[Sequence[str], bytes | None], str]
type Answers = Callable[[str, str], bool]
type Say = Callable[[str], None]
type MachineLifecycle = Literal["running", "paused", "stopped", "created", "other"]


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
    lifecycle: MachineLifecycle = "stopped"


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
    if options.storage_gb < MIN_STORAGE_GB:
        raise SetupError(
            f"Storage size {options.storage_gb} GiB is too small; minimum is {MIN_STORAGE_GB} GiB "
            "for Chrome, Atlas, and the 10 GiB Project disk."
        )
    if not options.image.strip():
        raise SetupError("Image must not be empty.")
    return f"http://127.0.0.1:{options.port}"


def _validate_checkout(checkout: Path) -> None:
    if (
        not (checkout / "cloud_computer").is_dir()
        or not (checkout / "infra" / "cloud-computer" / "provision.sh").is_file()
    ):
        raise SetupError(
            f"Checkout at {checkout} is missing `cloud_computer/` or "
            "`infra/cloud-computer/provision.sh`."
        )


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _merged_env() -> dict[str, str]:
    env = paths.program_environment()
    home = os.environ.get("HOME")
    if home:
        env["HOME"] = home
    caller_path = os.environ.get("PATH")
    if caller_path:
        base_path = env.get("PATH", "")
        env["PATH"] = f"{caller_path}{os.pathsep}{base_path}" if base_path else caller_path
    for name in _SMOLVM_ENV_PASSTHROUGH:
        value = os.environ.get(name)
        if value:
            env[name] = value
    return env


def _runner_for_binary(binary: Path) -> Smolvm:
    env = _merged_env()

    def _run(argv: Sequence[str], stdin: bytes | None = None) -> str:
        try:
            done = subprocess.run(
                [str(binary), *argv],
                input=stdin,
                capture_output=True,
                env=env,
                timeout=SMOLVM_STEP_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as timed_out:
            raise SetupError(
                f"smolvm {' '.join(argv[:3])} timed out after {SMOLVM_STEP_TIMEOUT_S} s."
            ) from timed_out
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


def _is_not_found_error(message: str) -> bool:
    with contextlib.suppress(ValueError):
        payload: object = json.loads(message)
        if isinstance(payload, dict):
            error = cast("dict[str, object]", payload).get("error")
            if isinstance(error, dict):
                return cast("dict[str, object]", error).get("code") == "NOT_FOUND"
    lowered = message.lower()
    return "not found" in lowered or "no such machine" in lowered


def _parse_lifecycle(raw_state: str) -> MachineLifecycle:
    mapping: dict[str, MachineLifecycle] = {
        "running": "running",
        "paused": "paused",
        "stopped": "stopped",
        "created": "created",
    }
    return mapping.get(raw_state, "other")


def _inspect(smolvm: Smolvm) -> MachineSummary | None:
    try:
        raw = smolvm(
            [
                "machine",
                "status",
                "--error-format",
                "json",
                "--state-dir",
                str(_state_dir()),
                "--name",
                NAME,
                "--json",
            ],
            None,
        )
    except SetupError as failed:
        if _is_not_found_error(str(failed)):
            return None
        raise
    try:
        parsed: object = json.loads(raw)
    except ValueError as bad:
        raise SetupError(f"Unexpected output from smolvm status: {bad}") from bad
    if not isinstance(parsed, dict):
        return None
    data = cast("dict[str, object]", parsed)
    raw_state = str(data.get("state", "")).lower()
    lifecycle = _parse_lifecycle(raw_state)
    return MachineSummary(
        is_running=lifecycle == "running",
        is_paused=lifecycle == "paused",
        host_port=_find_service_port(data.get("port_mappings")),
        image=str(data.get("image", "")),
        lifecycle=lifecycle,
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


def _state_args(*extra: str) -> list[str]:
    return ["--state-dir", str(_state_dir()), "--name", NAME, *extra]


def _delete_machine(smolvm: Smolvm) -> None:
    smolvm(["machine", "delete", *_state_args("--force")], None)


def _stop_running_machine(smolvm: Smolvm) -> None:
    try:
        smolvm(["machine", "stop", *_state_args()], None)
    except SetupError:
        smolvm(["machine", "stop", *_state_args("--force")], None)


def _start_machine(smolvm: Smolvm, *, created: bool, port: int) -> None:
    try:
        smolvm(["machine", "start", *_state_args("--branchable")], None)
    except SetupError as failed:
        if created:
            with contextlib.suppress(SetupError):
                _delete_machine(smolvm)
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
    sup = "/run/atlas-supervisor.pid"
    srv = "/run/cloud-computer-serve.pid"
    check_cmd = (
        f'([ -r {sup} ] && kill -0 "$(cat {sup})") || ([ -r {srv} ] && kill -0 "$(cat {srv})")'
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


def _rotate_key_and_connect(smolvm: Smolvm, address: str, *, answers: Answers, tell: Say) -> str:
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
                f"The smolvm cloud computer doesn't answer at {address}. "
                "Inspect its logs with `atlas cloud-computer smolvm logs`."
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


def _ensure_running_vm(
    runner: Smolvm,
    existing: MachineSummary | None,
    opts: SmolvmOptions,
    *,
    tell: Say,
) -> bool:
    if existing is None:
        tell(f"Creating smolvm microVM `{NAME}` from {opts.image} ({opts.storage_gb} GiB)...")
        _create_machine(runner, opts)
        _start_machine(runner, created=True, port=opts.port)
        return True
    if existing.host_port is not None and existing.host_port != opts.port:
        raise SetupError(
            f"Atlas's smolvm cloud computer already listens on 127.0.0.1:{existing.host_port}. "
            f"Pass `--port {existing.host_port}` to keep it, or run "
            "`atlas cloud-computer smolvm remove` first."
        )
    if existing.is_paused:
        tell("Resuming the paused smolvm cloud computer...")
        runner(["machine", "resume", "--state-dir", str(_state_dir()), "--name", NAME], None)
    elif not existing.is_running:
        tell("Starting Atlas's smolvm cloud computer...")
        _start_machine(runner, created=False, port=opts.port)
    return False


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
    repo = checkout or paths.checkout()
    _validate_checkout(repo)
    tell: Say = say or (lambda _line: None)
    runner = smolvm or _make_runner(tell)
    check_answers = answers or _service_answers

    existing = _inspect(runner)
    created = _ensure_running_vm(runner, existing, opts, tell=tell)

    digest = source_digest(repo)
    current_setup = _set_up_with(runner)
    if current_setup != digest:
        was_live = not created and current_setup is not None and _supervisor_alive(runner)
        tell("Setting up Atlas inside the smolvm microVM (about two minutes the first time)...")
        _provision(runner, repo, digest)
        if was_live:
            tell("Restarting the smolvm cloud computer so it runs the new code...")
            _stop_running_machine(runner)
            _start_machine(runner, created=False, port=opts.port)
    elif existing is not None and (existing.is_running or existing.is_paused):
        if not _supervisor_alive(runner):
            tell("Restarting the smolvm cloud computer because its service stopped...")
            _stop_running_machine(runner)
            _start_machine(runner, created=False, port=opts.port)

    return _rotate_key_and_connect(runner, address, answers=check_answers, tell=tell)


def smolvm_status(smolvm: Smolvm | None = None) -> MachineSummary | None:
    """Current summary of Atlas's smolvm cloud computer, or None if not created yet."""
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        return None
    return _inspect(runner)


def smolvm_stop(smolvm: Smolvm | None = None) -> bool:
    """Stop Atlas's running smolvm cloud computer. Returns False if it was not running."""
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        return False
    existing = _inspect(runner)
    if existing is None or not existing.is_running:
        return False
    _stop_running_machine(runner)
    return True


def _require_machine(smolvm: Smolvm | None) -> tuple[Smolvm, MachineSummary]:
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        raise SetupError("Atlas's smolvm cloud computer has not been created yet.")
    existing = _inspect(runner)
    if existing is None:
        raise SetupError("Atlas's smolvm cloud computer has not been created yet.")
    return runner, existing


def smolvm_pause(smolvm: Smolvm | None = None) -> bool:
    """Save RAM and disk durably and stop the microVM. Returns False if already paused."""
    runner, existing = _require_machine(smolvm)
    if existing.is_paused:
        return False
    if not existing.is_running:
        raise SetupError(
            "Atlas's smolvm cloud computer is not running; start it with "
            "`atlas cloud-computer smolvm` first."
        )
    runner(["machine", "pause", "--state-dir", str(_state_dir()), "--name", NAME], None)
    return True


def smolvm_resume(smolvm: Smolvm | None = None) -> bool:
    """Resume a paused smolvm cloud computer. Returns False if already running."""
    runner, existing = _require_machine(smolvm)
    if existing.is_running:
        return False
    if not existing.is_paused:
        raise SetupError(
            "Atlas's smolvm cloud computer is stopped (not paused); run "
            "`atlas cloud-computer smolvm` to start it."
        )
    runner(["machine", "resume", "--state-dir", str(_state_dir()), "--name", NAME], None)
    return True


def smolvm_checkpoints() -> list[str]:
    """Names of saved smolvm checkpoints in sorted order (read-only, never downloads)."""
    folder = _checkpoints_dir()
    if not folder.is_dir():
        return []
    return sorted(
        entry.name.removesuffix(".checkpoint")
        for entry in folder.iterdir()
        if entry.name.endswith(".checkpoint")
    )


def smolvm_logs(lines: int = 50, smolvm: Smolvm | None = None) -> str:
    """Tail `/var/log/atlas-supervisor.log` from the running smolvm cloud computer."""
    if lines < 1:
        raise SetupError("Line count must be at least 1.")
    runner, existing = _require_machine(smolvm)
    if not existing.is_running:
        raise SetupError(
            "Atlas's smolvm cloud computer is not running; start it with "
            "`atlas cloud-computer smolvm` to inspect live logs."
        )
    return _exec(runner, ["tail", "-n", str(lines), "/var/log/atlas-supervisor.log"])


def smolvm_checkpoint(
    checkpoint_name: str,
    smolvm: Smolvm | None = None,
    *,
    force: bool = False,
    say: Say | None = None,
) -> Path:
    """Save an incremental checkpoint of the running smolvm cloud computer."""
    output = _checkpoint_file(checkpoint_name)
    if output.exists() and not force:
        raise SetupError(
            f"Checkpoint `{checkpoint_name}` already exists at {output}. "
            "Pick another name or pass `--force` to replace it."
        )
    runner, existing = _require_machine(smolvm)
    if not existing.is_running:
        raise SetupError(
            "Atlas's smolvm cloud computer must be running to save a checkpoint; "
            "run `atlas cloud-computer smolvm` first."
        )
    _checkpoint_store().mkdir(parents=True, exist_ok=True)
    if say is not None:
        say(f"Saving smolvm checkpoint `{checkpoint_name}`...")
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
    port: int | None = None,
    answers: Answers | None = None,
    say: Say | None = None,
) -> str:
    """Rewind Atlas's smolvm cloud computer to a named checkpoint, rotate its key, and reconnect."""
    checkpoint = _checkpoint_file(checkpoint_name)
    if not checkpoint.exists():
        raise SetupError(f"Checkpoint `{checkpoint_name}` does not exist at {checkpoint}.")
    tell: Say = say or (lambda _line: None)
    runner = smolvm or _make_runner(tell)
    check_answers = answers or _service_answers

    existing = _inspect(runner)
    default_port = existing.host_port if existing and existing.host_port else PORT
    target_port = port if port is not None else default_port
    address = _validate_options(SmolvmOptions(port=target_port))

    will_free = existing is not None and existing.is_running and existing.host_port == target_port
    if not will_free and not _port_is_free(target_port):
        raise SetupError(
            f"Port 127.0.0.1:{target_port} is already in use; pass another `--port` so the "
            "existing smolvm cloud computer is not disrupted."
        )

    if existing is not None:
        if existing.is_running:
            _stop_running_machine(runner)
        _delete_machine(runner)

    _state_dir().mkdir(parents=True, exist_ok=True)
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
            f"{target_port}:{SERVICE_PORT}",
        ],
        None,
    )
    _start_machine(runner, created=True, port=target_port)
    return _rotate_key_and_connect(runner, address, answers=check_answers, tell=tell)


def smolvm_remove(smolvm: Smolvm | None = None) -> bool:
    """Stop (if running) and delete Atlas's smolvm cloud computer. Returns True if removed."""
    runner = smolvm or _make_readonly_runner()
    if runner is None:
        return False
    existing = _inspect(runner)
    if existing is None:
        return False
    if existing.is_running:
        with contextlib.suppress(SetupError):
            _stop_running_machine(runner)
    _delete_machine(runner)
    return True


def _say_line(line: str) -> None:
    print(line, flush=True)


def _print_status() -> None:
    summary = smolvm_status()
    if summary is None:
        print("Atlas's smolvm cloud computer has not been created yet.")
        return
    addr = f"http://127.0.0.1:{summary.host_port}" if summary.host_port else "none"
    print(f"smolvm cloud computer: {summary.lifecycle} (address={addr}, image={summary.image})")


def _print_checkpoints() -> None:
    names = smolvm_checkpoints()
    if not names:
        print("No smolvm checkpoints saved yet.")
        return
    for name in names:
        print(name)


def _dispatch_simple(action: str) -> bool:
    if action == "status":
        _print_status()
        return True
    if action == "checkpoints":
        _print_checkpoints()
        return True
    toggles: dict[str, tuple[Callable[[], bool], str, str]] = {
        "stop": (
            smolvm_stop,
            "Atlas's smolvm cloud computer is stopped.",
            "Atlas's smolvm cloud computer was not running.",
        ),
        "pause": (
            smolvm_pause,
            "Atlas's smolvm cloud computer is paused.",
            "Atlas's smolvm cloud computer is already paused.",
        ),
        "resume": (
            smolvm_resume,
            "Atlas's smolvm cloud computer is resumed.",
            "Atlas's smolvm cloud computer is already running.",
        ),
        "remove": (
            smolvm_remove,
            "Removed Atlas's smolvm cloud computer.",
            "Atlas's smolvm cloud computer does not exist.",
        ),
    }
    entry = toggles.get(action)
    if entry is None:
        return False
    fn, done_msg, noop_msg = entry
    print(done_msg if fn() else noop_msg)
    return True


def run_cli(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Execute `atlas cloud-computer smolvm ...` and exit cleanly on `SetupError`."""
    action = str(getattr(args, "smolvm_action", None) or "up")
    try:
        if _dispatch_simple(action):
            return
        if action == "logs":
            print(smolvm_logs(lines=int(args.lines)))
            return
        if action == "checkpoint":
            output = smolvm_checkpoint(
                str(args.checkpoint_name), force=bool(args.force), say=_say_line
            )
            print(f"Saved smolvm checkpoint `{args.checkpoint_name}` at {output}.")
            return
        if action == "rewind":
            address = smolvm_rewind(str(args.checkpoint_name), port=args.port, say=_say_line)
            print(f"Rewound smolvm cloud computer to `{args.checkpoint_name}` at {address}.")
            print("Restart atlas serve if it is running, so it connects.")
            return
        opts = SmolvmOptions(
            port=int(args.port), image=str(args.image), storage_gb=int(args.storage)
        )
        address = run_in_smolvm(options=opts, say=_say_line)
        print(f"Atlas's cloud computer runs in smolvm at {address}, and this profile uses it.")
        print("Restart atlas serve if it is running, so it connects.")
    except SetupError as failed:
        parser.exit(1, f"atlas cloud-computer smolvm: {failed}\n")
