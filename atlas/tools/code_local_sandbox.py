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
_SANDBOX_UV_CACHE_DIR = "/tmp/atlas-uv-cache"
_SANDBOX_XDG_CACHE_HOME = "/tmp/atlas-cache"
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


def _prepend_path(env: dict[str, str], bin_dir: str) -> None:
    existing = env.get("PATH", "")
    parts = [part for part in existing.split(os.pathsep) if part]
    if parts and parts[0] == bin_dir:
        return
    env["PATH"] = f"{bin_dir}{os.pathsep}{existing}" if existing else bin_dir


def _sandbox_tool_env(scrubbed_env: dict[str, str], root: Path) -> dict[str, str]:
    """Configure writable `/tmp` caches, offline `uv`, and active venv paths for sandboxed runs."""
    env = dict(scrubbed_env)
    env["TMPDIR"] = "/tmp"
    env["TEMP"] = "/tmp"
    env["TMP"] = "/tmp"
    env.pop("ATLAS_HOME", None)
    env["UV_CACHE_DIR"] = _SANDBOX_UV_CACHE_DIR
    env["XDG_CACHE_HOME"] = _SANDBOX_XDG_CACHE_HOME
    env["UV_OFFLINE"] = "1"
    env["UV_NO_SYNC"] = "1"

    local_venv = root / ".venv"
    if local_venv.is_dir():
        venv_str = str(local_venv)
        env["VIRTUAL_ENV"] = venv_str
        env["UV_PROJECT_ENVIRONMENT"] = venv_str
        _prepend_path(env, str(local_venv / "bin"))
    elif sys.prefix != sys.base_prefix and Path(sys.prefix).is_dir():
        env["VIRTUAL_ENV"] = sys.prefix
        env["UV_PROJECT_ENVIRONMENT"] = sys.prefix
        _prepend_path(env, str(Path(sys.prefix) / "bin"))

    return env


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


def _resolve_relative_dir(base: Path, raw_target: str) -> Path | None:
    cleaned = raw_target.strip()
    if not cleaned:
        return None
    candidate = Path(cleaned)
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    return resolved if resolved.is_dir() else None


def _read_trimmed(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _worktree_git_common_dir(root: Path) -> Path | None:
    """When `root` is a linked git worktree, return its external git common dir so `git add` and
    `git commit` can update refs/objects without exposing the main checkout's working tree."""
    raw = _read_trimmed(root / ".git")
    if raw is None or not raw.lower().startswith("gitdir:"):
        return None
    gitdir = _resolve_relative_dir(root, raw[len("gitdir:") :])
    if gitdir is None:
        return None

    common_raw = _read_trimmed(gitdir / "commondir")
    target = _resolve_relative_dir(gitdir, common_raw) if common_raw else gitdir
    if target is None or not (target / "HEAD").is_file():
        return None

    resolved_root = root.resolve()
    if target == resolved_root or resolved_root in target.parents:
        return None
    return target


def _build_bwrap_argv(bwrap_bin: str, root: Path, work_dir: Path, command: str) -> tuple[str, ...]:
    root_str = str(root)
    work_str = str(work_dir)
    argv: list[str] = [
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
    ]
    if (git_common := _worktree_git_common_dir(root)) is not None:
        common_str = str(git_common)
        argv.extend(("--bind", common_str, common_str))
    argv.extend(("--chdir", work_str, "--", "/bin/sh", "-c", command))
    return tuple(argv)


def _escape_sbpl_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace('"', '\\"')


def _build_seatbelt_profile(root: Path) -> str:
    escaped_root = _escape_sbpl_path(root)
    extra_write = ""
    if (git_common := _worktree_git_common_dir(root)) is not None:
        extra_write = f' (subpath "{_escape_sbpl_path(git_common)}")'
    # Go, Node, and uv binaries panic on macOS under `(deny default)` without `sysctl-read`,
    # `file-ioctl`, same-sandbox signals, executable mappings, and read-only system Mach lookups.
    return (
        "(version 1)"
        "(deny default)"
        "(allow process*)"
        "(allow signal (target same-sandbox))"
        "(allow sysctl-read)"
        "(allow file-read*)"
        "(allow file-map-executable)"
        "(allow file-ioctl)"
        "(allow ipc-posix-shm*)"
        "(allow mach-lookup"
        ' (global-name "com.apple.system.opendirectoryd.libinfo")'
        ' (global-name "com.apple.system.logger")'
        ' (global-name "com.apple.system.notification_center")'
        ' (global-name "com.apple.SystemConfiguration.configd"))'
        "(deny file-write*)"
        f'(allow file-write* (subpath "{escaped_root}"){extra_write} '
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
                env=_sandbox_tool_env(scrubbed_env, root),
                sandboxed=True,
                backend="bwrap",
            )

    if sys.platform == "darwin":
        seatbelt_bin = _find_seatbelt_binary()
        if seatbelt_bin is not None:
            profile = _build_seatbelt_profile(root)
            return SandboxPlan(
                argv=(seatbelt_bin, "-p", profile, "/bin/sh", "-c", command),
                env=_sandbox_tool_env(scrubbed_env, root),
                sandboxed=True,
                backend="seatbelt",
            )

    return SandboxPlan(
        argv=base_argv,
        env=scrubbed_env,
        sandboxed=False,
        backend="none",
    )
