from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any

import pytest

from atlas.tools import code_local_sandbox
from atlas.tools.code_local_sandbox import (
    build_shell_invocation,
    reset_sandbox_probe_cache,
    scrub_sandbox_env,
)
from atlas.tools.code_local_shell import (
    ShellCheckOptions,
    ShellRunOptions,
    check_shell,
    run_shell,
    stop_shell,
)


def test_scrub_sandbox_env_strips_secrets_and_keeps_tooling_vars() -> None:
    raw_env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/dev",
        "LANG": "en_US.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TERM": "xterm-256color",
        "TMPDIR": "/tmp",
        "VIRTUAL_ENV": "/home/dev/.venv",
        "UV_CACHE_DIR": "/home/dev/.cache/uv",
        "NODE_OPTIONS": "--max-old-space-size=4096",
        "BUN_INSTALL": "/home/dev/.bun",
        "CI": "true",
        "OPENAI_API_KEY": "sk-openai",
        "ANTHROPIC_API_KEY": "sk-ant",
        "DEEPSEEK_BASE_URL": "https://api.deepseek.com",
        "GEMINI_MODEL": "gemini-2.5-pro",
        "AWS_ACCESS_KEY_ID": "AKIA123",
        "AWS_SECRET_ACCESS_KEY": "secret-aws",
        "GH_TOKEN": "ghp_123",
        "GITHUB_TOKEN": "ghs_456",
        "CUSTOM_SECRET_VALUE": "shh",
        "NODE_AUTH_TOKEN": "npm_tok",
        "MY_SERVICE_API_KEY": "svc-key",
    }

    cleaned = scrub_sandbox_env(raw_env)

    for kept in (
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "TERM",
        "TMPDIR",
        "VIRTUAL_ENV",
        "UV_CACHE_DIR",
        "NODE_OPTIONS",
        "BUN_INSTALL",
        "CI",
    ):
        assert cleaned[kept] == raw_env[kept]

    for stripped in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_BASE_URL",
        "GEMINI_MODEL",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "CUSTOM_SECRET_VALUE",
        "NODE_AUTH_TOKEN",
        "MY_SERVICE_API_KEY",
    ):
        assert stripped not in cleaned


def _which_bwrap(name: str) -> str | None:
    return "/usr/bin/bwrap" if name == "bwrap" else None


def _which_seatbelt(name: str) -> str | None:
    return "/usr/bin/sandbox-exec" if name == "sandbox-exec" else None


def test_build_shell_invocation_linux_bwrap_and_probe_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reset_sandbox_probe_cache()
    probe_calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        probe_calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(code_local_sandbox.sys, "platform", "linux")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_bwrap)
    monkeypatch.setattr(code_local_sandbox.subprocess, "run", fake_run)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-hidden")

    root = tmp_path / "ws"
    sub = root / "pkg"
    sub.mkdir(parents=True)

    plan = build_shell_invocation(root, sub, "echo hi", unsandboxed=False)
    assert plan.sandboxed is True
    assert plan.backend == "bwrap"
    assert plan.argv == (
        "/usr/bin/bwrap",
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
        str(root),
        str(root),
        "--chdir",
        str(sub),
        "--",
        "/bin/sh",
        "-c",
        "echo hi",
    )
    assert "OPENAI_API_KEY" not in plan.env
    assert len(probe_calls) == 1

    # Second call reuses the cached probe result.
    plan_again = build_shell_invocation(root, sub, "ls", unsandboxed=False)
    assert plan_again.sandboxed is True
    assert len(probe_calls) == 1

    reset_sandbox_probe_cache()


def test_build_shell_invocation_linux_bwrap_probe_failure_falls_back(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reset_sandbox_probe_cache()

    def failing_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(cmd, returncode=1, stdout=b"", stderr=b"denied")

    monkeypatch.setattr(code_local_sandbox.sys, "platform", "linux")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_bwrap)
    monkeypatch.setattr(code_local_sandbox.subprocess, "run", failing_run)
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_secret")

    plan = build_shell_invocation(tmp_path, tmp_path, "echo fallback", unsandboxed=False)
    assert plan.sandboxed is False
    assert plan.backend == "none"
    assert plan.argv == ("/bin/sh", "-c", "echo fallback")
    assert "GITHUB_TOKEN" not in plan.env

    reset_sandbox_probe_cache()


def test_build_shell_invocation_macos_seatbelt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reset_sandbox_probe_cache()
    monkeypatch.setattr(code_local_sandbox.sys, "platform", "darwin")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_seatbelt)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-hidden")

    plan = build_shell_invocation(tmp_path, tmp_path, "pwd", unsandboxed=False)
    assert plan.sandboxed is True
    assert plan.backend == "seatbelt"
    assert plan.argv[0] == "/usr/bin/sandbox-exec"
    assert plan.argv[1] == "-p"
    profile = plan.argv[2]
    assert "(version 1)" in profile
    assert "(deny default)" in profile
    assert f'(subpath "{tmp_path}")' in profile
    assert "(deny network*)" in profile
    assert plan.argv[3:] == ("/bin/sh", "-c", "pwd")
    assert "ANTHROPIC_API_KEY" not in plan.env


def test_build_shell_invocation_unsandboxed_bypasses_sandbox(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-host-visible")
    plan = build_shell_invocation(tmp_path, tmp_path, "echo raw", unsandboxed=True)
    assert plan.sandboxed is False
    assert plan.backend == "none"
    assert plan.argv == ("/bin/sh", "-c", "echo raw")
    assert plan.env.get("OPENAI_API_KEY") == "sk-host-visible"


def test_live_run_shell_streams_chunks_and_tracks_sandbox_status(tmp_path: Path) -> None:
    reset_sandbox_probe_cache()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    expected_plan = build_shell_invocation(workspace, workspace, "true", unsandboxed=False)

    async def _exercise() -> None:
        chunks: list[str] = []
        cmd = "printf 'chunk-1\\n'; sleep 0.15; printf 'chunk-2\\n'"
        res = await run_shell(
            workspace,
            cmd,
            ShellRunOptions(seconds=10, on_output=chunks.append),
        )
        assert res["exit_code"] == 0
        assert res["sandboxed"] is expected_plan.sandboxed
        assert "chunk-1" in res["output"]
        assert "chunk-2" in res["output"]
        assert len(chunks) >= 2
        assert "".join(chunks) == res["output"]

        raw = await run_shell(
            workspace,
            "printf 'host-run\\n'",
            ShellRunOptions(seconds=10, unsandboxed=True),
        )
        assert raw["exit_code"] == 0
        assert raw["sandboxed"] is False
        assert "host-run" in raw["output"]

        bg_chunks: list[str] = []
        bg_cmd = "printf 'bg-1\\n'; sleep 0.15; printf 'bg-2\\n'; sleep 5"
        started = await run_shell(
            workspace,
            bg_cmd,
            ShellRunOptions(seconds=0, background=True, on_output=bg_chunks.append),
        )
        assert started["running"] is True
        assert started["sandboxed"] is expected_plan.sandboxed
        job_id = started["job_id"]
        assert isinstance(job_id, str)

        checked = await check_shell(job_id, ShellCheckOptions(seconds=5, pattern="bg-2"))
        assert checked["sandboxed"] is expected_plan.sandboxed
        assert "bg-1" in checked["output"]
        assert "bg-2" in checked["output"]
        await asyncio.sleep(0.05)
        assert "bg-1" in "".join(bg_chunks)
        assert "bg-2" in "".join(bg_chunks)

        stopped = await stop_shell(job_id)
        assert stopped["stopped"] is True

    asyncio.run(_exercise())
