"""Managed SSH reverse-tunnel and remote headless `atlas node` process supervisor.

Launches `ssh -T -R 127.0.0.1:<remote_port>:127.0.0.1:<local_port> -- <host> <remote_cmd>`
through `process_families.start_async` with `shell=False` and a scrubbed environment, delivers a
fresh per-device bearer token over child stdin (never on argv), waits for the remote node to
attach on `/device`, and tears down every process group and ephemeral token on disconnect or
engine shutdown.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import re
import shlex
from dataclasses import dataclass
from typing import Literal

from atlas import paths, process_families, profile_tokens
from atlas.devices.devices import Devices

logger = logging.getLogger(__name__)

type SshHostState = Literal["available", "connecting", "connected", "error"]

_DEFAULT_REMOTE_PORT_BASE = 18700
_REMOTE_PORT_SPAN = 900
_POLL_STEP_S = 0.05
_STOP_GRACE_S = 2.0
_MAX_STDERR_BYTES = 4096
_HOST_RE = re.compile(r"^[A-Za-z0-9:][A-Za-z0-9._@:+-]{0,199}$")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_SSH_PASSTHROUGH_ENV = (
    "HOME",
    "USER",
    "LOGNAME",
    "SSH_AUTH_SOCK",
    "SSH_AGENT_PID",
    "XDG_RUNTIME_DIR",
    "KRB5CCNAME",
)


class SshHostValidationError(ValueError):
    """Raised when an SSH host alias or remote command path fails safety validation."""


class SshConnectError(RuntimeError):
    """Raised when launching the SSH reverse tunnel or remote `atlas node` fails."""


@dataclass(frozen=True)
class SshConnectOptions:
    """Parameters controlling one managed SSH reverse-tunnel connection."""

    name: str | None = None
    remote_atlas: str | None = None
    engine_port: int = 8700
    within_s: float = 20.0


@dataclass(frozen=True)
class ConnectedSshNode:
    """Public metadata for an active SSH-managed `atlas node` connection."""

    host: str
    device_id: str
    name: str
    remote_port: int
    token_id: str


@dataclass
class _ManagedTunnel:
    host: str
    device_id: str
    name: str
    remote_port: int
    token_id: str
    proc: asyncio.subprocess.Process
    family: process_families.Family

    def alive(self) -> bool:
        return self.proc.returncode is None


def validate_ssh_host(host: str) -> str:
    """Validate an SSH host alias or `user@host` target, refusing flags and metacharacters."""
    if not host or len(host) > 200:
        raise SshHostValidationError("SSH host must be between 1 and 200 characters.")
    if host.startswith("-"):
        raise SshHostValidationError("SSH host cannot start with '-'.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in host):
        raise SshHostValidationError("SSH host cannot contain whitespace or control characters.")
    if not _HOST_RE.fullmatch(host):
        raise SshHostValidationError(f"SSH host {host!r} contains disallowed characters.")
    return host


def _validate_remote_atlas(remote_atlas: str | None) -> str:
    if remote_atlas is None:
        return "atlas"
    cleaned = remote_atlas.strip()
    if not cleaned:
        return "atlas"
    if len(cleaned) > 240 or cleaned.startswith("-"):
        raise SshHostValidationError("Invalid remote_atlas executable path.")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch in "\r\n" for ch in cleaned):
        raise SshHostValidationError("remote_atlas cannot contain control characters.")
    return cleaned


def _device_id_for_host(host: str) -> str:
    slug = _SAFE_SLUG_RE.sub("-", host.lower()).strip("-")[:24] or "host"
    digest = hashlib.sha256(host.encode("utf-8")).hexdigest()[:8]
    return f"node-ssh-{slug}-{digest}"


def _ssh_env() -> dict[str, str]:
    env = paths.program_environment()
    for name in _SSH_PASSTHROUGH_ENV:
        if (value := os.environ.get(name)) is not None:
            env[name] = value
    return env


def _build_ssh_argv(
    ssh_binary: str,
    host: str,
    remote_port: int,
    local_port: int,
    remote_cmd: str,
) -> list[str]:
    return [
        ssh_binary,
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-R",
        f"127.0.0.1:{remote_port}:127.0.0.1:{local_port}",
        "--",
        host,
        remote_cmd,
    ]


def _build_remote_command(
    remote_atlas: str,
    remote_port: int,
    device_id: str,
    label: str,
) -> str:
    return (
        f"{shlex.quote(remote_atlas)} node"
        f" --server http://127.0.0.1:{remote_port}"
        f" --token-stdin"
        f" --device-id {shlex.quote(device_id)}"
        f" --name {shlex.quote(label)}"
        f" --once"
    )


async def _terminate_tunnel(tunnel: _ManagedTunnel) -> None:
    if tunnel.alive():
        tunnel.family.terminate()
        with contextlib.suppress(TimeoutError, OSError):
            await asyncio.wait_for(tunnel.proc.wait(), timeout=_STOP_GRACE_S)
    tunnel.family.stop()
    if tunnel.proc.returncode is None:
        with contextlib.suppress(TimeoutError, OSError):
            await asyncio.wait_for(tunnel.proc.wait(), timeout=_STOP_GRACE_S)
    for stream in (tunnel.proc.stdout, tunnel.proc.stderr):
        if stream is not None:
            with contextlib.suppress(TimeoutError, OSError):
                await asyncio.wait_for(stream.read(), timeout=0.5)
    profile_tokens.revoke_device_token(tunnel.token_id)


async def _read_failure_detail(proc: asyncio.subprocess.Process, secret: str) -> str:
    chunks: list[bytes] = []
    for stream in (proc.stderr, proc.stdout):
        if stream is not None:
            with contextlib.suppress(TimeoutError, OSError):
                data = await asyncio.wait_for(stream.read(_MAX_STDERR_BYTES), timeout=1.0)
                if data:
                    chunks.append(data)
    text = b"\n".join(chunks).decode("utf-8", errors="replace")
    if secret:
        text = text.replace(secret, "[redacted]")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return f"ssh exited with code {proc.returncode}."
    return " | ".join(lines[-3:])


async def _send_token_and_close(proc: asyncio.subprocess.Process, token: str) -> None:
    if proc.stdin is None:
        return
    try:
        proc.stdin.write((token + "\n").encode("utf-8"))
        await proc.stdin.drain()
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        with contextlib.suppress(OSError):
            proc.stdin.close()
        with contextlib.suppress(OSError, RuntimeError):
            await proc.stdin.wait_closed()


async def _wait_until_attached(
    proc: asyncio.subprocess.Process,
    devices: Devices,
    device_id: str,
    within_s: float,
    secret: str,
) -> None:
    async with asyncio.timeout(within_s):
        while True:
            if device_id in devices.on_line():
                return
            if proc.returncode is not None:
                detail = await _read_failure_detail(proc, secret)
                raise SshConnectError(f"SSH node failed to start: {detail}")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=_POLL_STEP_S)


class SshNodeManager:
    """Supervises managed SSH reverse tunnels hosting headless `atlas node` workers."""

    def __init__(
        self,
        *,
        ssh_binary: str = "ssh",
        remote_port_base: int = _DEFAULT_REMOTE_PORT_BASE,
    ) -> None:
        self._ssh_binary = ssh_binary
        self._remote_port_base = remote_port_base
        self._by_host: dict[str, _ManagedTunnel] = {}
        self._by_device: dict[str, _ManagedTunnel] = {}
        self._connecting: set[str] = set()
        self._errors: dict[str, str] = {}

    def _prune_dead(self) -> None:
        dead_hosts = [host for host, tunnel in self._by_host.items() if not tunnel.alive()]
        for host in dead_hosts:
            tunnel = self._by_host.pop(host)
            if self._by_device.get(tunnel.device_id) is tunnel:
                self._by_device.pop(tunnel.device_id, None)
            profile_tokens.revoke_device_token(tunnel.token_id)

    def _allocate_remote_port(self, host: str) -> int:
        used = {tunnel.remote_port for tunnel in self._by_host.values()}
        digest = int(hashlib.sha256(host.encode("utf-8")).hexdigest()[:8], 16)
        start = digest % _REMOTE_PORT_SPAN
        for offset in range(_REMOTE_PORT_SPAN):
            candidate = self._remote_port_base + ((start + offset) % _REMOTE_PORT_SPAN)
            if candidate not in used:
                return candidate
        raise SshConnectError("No free SSH reverse-tunnel port available.")

    def host_for_device(self, device_id: str) -> str | None:
        """Return the managed SSH host alias for `device_id`, or `None` if not SSH-managed."""
        self._prune_dead()
        tunnel = self._by_device.get(device_id)
        return tunnel.host if tunnel is not None else None

    def status_for_host(
        self, host: str, devices: Devices
    ) -> tuple[SshHostState, str | None, str | None]:
        """Return `(status, device_id, error)` for `host`."""
        self._prune_dead()
        if host in self._connecting:
            return "connecting", _device_id_for_host(host), None
        tunnel = self._by_host.get(host)
        if tunnel is not None and tunnel.device_id in devices.on_line():
            return "connected", tunnel.device_id, None
        if (err := self._errors.get(host)) is not None:
            return "error", None, err
        return "available", None, None

    async def connect(
        self,
        host: str,
        devices: Devices,
        options: SshConnectOptions | None = None,
    ) -> ConnectedSshNode:
        """Launch `ssh -R ... atlas node --token-stdin` and wait until it attaches on `/device`."""
        opts = options or SshConnectOptions()
        validated_host = validate_ssh_host(host)
        remote_atlas = _validate_remote_atlas(opts.remote_atlas)
        if not (1 <= opts.engine_port <= 65535):
            raise SshHostValidationError(f"Invalid engine port: {opts.engine_port}")

        self._prune_dead()
        existing = self._by_host.get(validated_host)
        if existing is not None and existing.device_id in devices.on_line():
            return ConnectedSshNode(
                host=existing.host,
                device_id=existing.device_id,
                name=existing.name,
                remote_port=existing.remote_port,
                token_id=existing.token_id,
            )
        if existing is not None:
            await self.disconnect(host=validated_host)

        if validated_host in self._connecting:
            raise SshConnectError(f"Already connecting to SSH host {validated_host!r}.")

        return await self._launch_and_attach(validated_host, remote_atlas, devices, opts)

    async def _launch_and_attach(
        self,
        host: str,
        remote_atlas: str,
        devices: Devices,
        opts: SshConnectOptions,
    ) -> ConnectedSshNode:
        device_id = _device_id_for_host(host)
        label = (opts.name or "").strip() or host
        remote_port = self._allocate_remote_port(host)
        token_record, raw_token = profile_tokens.create_device_token(f"ssh:{host}")
        remote_cmd = _build_remote_command(remote_atlas, remote_port, device_id, label)
        argv = _build_ssh_argv(self._ssh_binary, host, remote_port, opts.engine_port, remote_cmd)

        self._connecting.add(host)
        self._errors.pop(host, None)
        tunnel: _ManagedTunnel | None = None
        try:
            try:
                proc, family = await process_families.start_async(
                    argv,
                    env=_ssh_env(),
                    options=process_families.SpawnOptions(
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    ),
                )
            except FileNotFoundError as error:
                raise SshConnectError(
                    f"SSH client {self._ssh_binary!r} is not installed."
                ) from error
            except OSError as error:
                raise SshConnectError(f"Failed to start ssh for {host!r}: {error}") from error

            tunnel = _ManagedTunnel(
                host=host,
                device_id=device_id,
                name=label,
                remote_port=remote_port,
                token_id=token_record.id,
                proc=proc,
                family=family,
            )
            await _send_token_and_close(proc, raw_token)
            try:
                await _wait_until_attached(proc, devices, device_id, opts.within_s, raw_token)
            except TimeoutError as error:
                detail = (
                    await _read_failure_detail(proc, raw_token)
                    if proc.returncode is not None
                    else f"timed out after {opts.within_s:g}s waiting for {host!r} to attach"
                )
                raise SshConnectError(f"SSH node did not connect: {detail}") from error

            self._by_host[host] = tunnel
            self._by_device[device_id] = tunnel
            return ConnectedSshNode(
                host=host,
                device_id=device_id,
                name=label,
                remote_port=remote_port,
                token_id=token_record.id,
            )
        except BaseException as error:
            if isinstance(error, SshConnectError):
                self._errors[host] = str(error)
            if tunnel is not None:
                await _terminate_tunnel(tunnel)
            else:
                profile_tokens.revoke_device_token(token_record.id)
            raise
        finally:
            self._connecting.discard(host)

    async def disconnect(self, *, host: str | None = None, device_id: str | None = None) -> bool:
        """Stop an active SSH reverse tunnel by `host` or `device_id` and revoke its token."""
        self._prune_dead()
        tunnel: _ManagedTunnel | None = None
        if host is not None:
            tunnel = self._by_host.get(host)
        if tunnel is None and device_id is not None:
            tunnel = self._by_device.get(device_id)
        if tunnel is None:
            return False
        self._by_host.pop(tunnel.host, None)
        if self._by_device.get(tunnel.device_id) is tunnel:
            self._by_device.pop(tunnel.device_id, None)
        self._errors.pop(tunnel.host, None)
        await _terminate_tunnel(tunnel)
        return True

    async def stop_all(self) -> None:
        """Stop every managed SSH tunnel and revoke its ephemeral device token."""
        tunnels = list(self._by_host.values())
        self._by_host.clear()
        self._by_device.clear()
        self._errors.clear()
        for tunnel in tunnels:
            try:
                await _terminate_tunnel(tunnel)
            except Exception:
                logger.exception("failed to stop SSH tunnel host=%s", tunnel.host)


__all__ = [
    "ConnectedSshNode",
    "SshConnectError",
    "SshConnectOptions",
    "SshHostState",
    "SshHostValidationError",
    "SshNodeManager",
    "validate_ssh_host",
]
