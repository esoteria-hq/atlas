"""OS-level sandbox command wrapping for engine-local Atlas Code shell execution.

Supports Linux Bubblewrap (`bwrap`) and macOS Seatbelt (`sandbox-exec`), with a
cached one-time capability probe and a clean fallback to scrubbed-environment
execution when the host kernel disallows unprivileged user namespaces.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas import paths

SandboxBackend = Literal["bwrap", "seatbelt", "none"]

_PROBE_TIMEOUT_SECONDS = 5.0
_SEATBELT_BIN = "/usr/bin/sandbox-exec"
_SECRET_EXACT_KEYS: frozenset[str] = frozenset(
    {
        "API_KEY",
        "SECRET",
        "TOKEN",
        "GH_TOKEN",
        "GITHUB_TOKEN",
    }
)
_SECRET_PREFIXES: tuple[str, ...] = (
    "AWS_",
    "ANTHROPIC_",
    "OPENAI_",
    "DEEPSEEK_",
    "GEMINI_",
    "SECRET_",
    "TOKEN_",
)
_SECRET_SUBSTRINGS: tuple[str, ...] = ("_SECRET", "_TOKEN")

_bwrap_probe_cache: dict[str, bool] = {}


@dataclass(frozen=True)
class SandboxPlan:
    """Resolved command argv, environment, and sandbox status for a shell run."""

    argv: tuple[str, ...]
    env: dict[str, str]
    sandboxed: bool
    backend: SandboxBackend


def reset_sandbox_probe_cache() -> None:
    """Clear the cached Linux `bwrap` capability probe result (for tests)."""
    _bwrap_probe_cache.clear()


def _is_secret_env_key(key: str) -> bool:
    upper = key.upper()
    if upper in _SECRET_EXACT_KEYS or upper.endswith("_API_KEY"):
        return True
    if upper.startswith(_SECRET_PREFIXES):
        return True
    return any(part in upper for part in _SECRET_SUBSTRINGS)


def scrub_sandbox_env(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of `source` (default `os.environ`) with secret variables stripped."""
    env_in = os.environ if source is None else source
    return {key: value for key, value in env_in.items() if not _is_secret_env_key(key)}


def _probe_bwrap(bwrap_bin: str) -> bool:
    cached = _bwrap_probe_cache.get(bwrap_bin)
    if cached is not None:
        return cached
    try:
        result = subprocess.run(
            [
                bwrap_bin,
                "--ro-bind",
                "/",
                "/",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--",
                "/bin/true",
            ],
            capture_output=True,
            check=False,
            env=paths.program_environment(),
            timeout=_PROBE_TIMEOUT_SECONDS,
        )
        ok = result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    _bwrap_probe_cache[bwrap_bin] = ok
    return ok


def _build_bwrap_argv(bwrap_bin: str, root: Path, work_dir: Path, command: str) -> tuple[str, ...]:
    root_str = str(root)
    work_str = str(work_dir)
    return (
        bwrap_bin,
        "--die-with-parent",
        "--new-session",
        "--unshare-net",
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--bind",
        root_str,
        root_str,
        "--chdir",
        work_str,
        "--",
        "/bin/sh",
        "-c",
        command,
    )


def _escape_sbpl_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace('"', '\\"')


def _build_seatbelt_profile(root: Path) -> str:
    escaped_root = _escape_sbpl_path(root)
    return (
        "(version 1)"
        "(deny default)"
        "(allow process*)"
        "(allow file-read*)"
        "(deny file-write*)"
        f'(allow file-write* (subpath "{escaped_root}") '
        '(subpath "/tmp") (subpath "/private/tmp") (subpath "/dev/null"))'
        "(deny network*)"
    )


def _find_seatbelt_binary() -> str | None:
    found = shutil.which("sandbox-exec")
    if found is not None:
        return found
    if Path(_SEATBELT_BIN).is_file():
        return _SEATBELT_BIN
    return None


def build_shell_invocation(
    root: Path,
    work_dir: Path,
    command: str,
    *,
    unsandboxed: bool,
) -> SandboxPlan:
    """Build the OS-sandboxed (or host) command invocation and environment."""
    base_argv = ("/bin/sh", "-c", command)
    if unsandboxed:
        return SandboxPlan(
            argv=base_argv,
            env=dict(os.environ),
            sandboxed=False,
            backend="none",
        )

    scrubbed_env = scrub_sandbox_env(os.environ)

    if sys.platform.startswith("linux"):
        bwrap_bin = shutil.which("bwrap")
        if bwrap_bin is not None and _probe_bwrap(bwrap_bin):
            return SandboxPlan(
                argv=_build_bwrap_argv(bwrap_bin, root, work_dir, command),
                env=scrubbed_env,
                sandboxed=True,
                backend="bwrap",
            )

    if sys.platform == "darwin":
        seatbelt_bin = _find_seatbelt_binary()
        if seatbelt_bin is not None:
            profile = _build_seatbelt_profile(root)
            return SandboxPlan(
                argv=(seatbelt_bin, "-p", profile, "/bin/sh", "-c", command),
                env=scrubbed_env,
                sandboxed=True,
                backend="seatbelt",
            )

    return SandboxPlan(
        argv=base_argv,
        env=scrubbed_env,
        sandboxed=False,
        backend="none",
    )
