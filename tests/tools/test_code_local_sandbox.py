from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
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

REPO_ROOT = Path(__file__).resolve().parents[2]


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
    assert plan.env["UV_CACHE_DIR"] == "/tmp/atlas-uv-cache"
    assert plan.env["XDG_CACHE_HOME"] == "/tmp/atlas-cache"
    assert plan.env["UV_OFFLINE"] == "1"
    assert plan.env["UV_NO_SYNC"] == "1"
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
    assert plan.env["UV_CACHE_DIR"] == "/tmp/atlas-uv-cache"
    assert plan.env["XDG_CACHE_HOME"] == "/tmp/atlas-cache"
    assert plan.env["UV_OFFLINE"] == "1"
    assert plan.env["UV_NO_SYNC"] == "1"


def test_build_shell_invocation_macos_seatbelt_allows_go_runtime_primitives(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reset_sandbox_probe_cache()
    monkeypatch.setattr(code_local_sandbox.sys, "platform", "darwin")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_seatbelt)

    plan = build_shell_invocation(tmp_path, tmp_path, "gh auth status", unsandboxed=False)
    profile = plan.argv[2]

    for required in (
        "(version 1)",
        "(deny default)",
        "(allow process*)",
        "(allow signal (target same-sandbox))",
        "(allow sysctl-read)",
        "(allow file-read*)",
        "(allow file-map-executable)",
        "(allow file-ioctl)",
        "(allow ipc-posix-shm*)",
        '(global-name "com.apple.system.opendirectoryd.libinfo")',
        '(global-name "com.apple.system.logger")',
        '(global-name "com.apple.system.notification_center")',
        '(global-name "com.apple.SystemConfiguration.configd")',
        "(deny file-write*)",
        f'(subpath "{tmp_path}")',
        '(subpath "/tmp")',
        '(subpath "/private/tmp")',
        '(subpath "/dev/null")',
        "(deny network*)",
    ):
        assert required in profile, f"missing {required!r} in Seatbelt profile: {profile}"

    assert "(allow network" not in profile
    assert "(allow sysctl-write" not in profile
    assert "com.apple.SecurityServer" not in profile
    assert profile.index("(deny file-write*)") < profile.index("(allow file-write*")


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


def test_sandbox_tool_env_prefers_workspace_venv_and_falls_back_to_active_venv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reset_sandbox_probe_cache()
    monkeypatch.setattr(code_local_sandbox.sys, "platform", "darwin")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_seatbelt)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("UV_CACHE_DIR", "/home/dev/.cache/uv")
    monkeypatch.setenv("XDG_CACHE_HOME", "/home/dev/.cache")

    engine_venv = tmp_path / "engine-venv"
    (engine_venv / "bin").mkdir(parents=True)
    monkeypatch.setattr(code_local_sandbox.sys, "prefix", str(engine_venv))
    monkeypatch.setattr(code_local_sandbox.sys, "base_prefix", "/usr")

    ws_with_venv = tmp_path / "repo-with-venv"
    local_venv = ws_with_venv / ".venv"
    (local_venv / "bin").mkdir(parents=True)
    plan_local = build_shell_invocation(ws_with_venv, ws_with_venv, "pytest", unsandboxed=False)
    assert plan_local.sandboxed is True
    assert plan_local.env["UV_CACHE_DIR"] == "/tmp/atlas-uv-cache"
    assert plan_local.env["XDG_CACHE_HOME"] == "/tmp/atlas-cache"
    assert plan_local.env["UV_OFFLINE"] == "1"
    assert plan_local.env["UV_NO_SYNC"] == "1"
    assert plan_local.env["VIRTUAL_ENV"] == str(local_venv)
    assert plan_local.env["UV_PROJECT_ENVIRONMENT"] == str(local_venv)
    assert plan_local.env["PATH"].split(os.pathsep)[0] == str(local_venv / "bin")

    ws_worktree = tmp_path / "repo-worktree"
    ws_worktree.mkdir()
    plan_worktree = build_shell_invocation(ws_worktree, ws_worktree, "pytest", unsandboxed=False)
    assert plan_worktree.sandboxed is True
    assert plan_worktree.env["VIRTUAL_ENV"] == str(engine_venv)
    assert plan_worktree.env["UV_PROJECT_ENVIRONMENT"] == str(engine_venv)
    assert plan_worktree.env["PATH"].split(os.pathsep)[0] == str(engine_venv / "bin")


def test_sandboxed_uv_run_pytest_succeeds_in_repo_and_worktree_without_venv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv binary not installed")
    monkeypatch.delenv("ATLAS_TEST_SHARD_DIR", raising=False)
    reset_sandbox_probe_cache()
    cmd = "uv run pytest tests/test_code_shell_policy.py -k test_read_only -q"

    repo_plan = build_shell_invocation(REPO_ROOT, REPO_ROOT, cmd, unsandboxed=False)
    if not repo_plan.sandboxed:
        pytest.skip("OS sandbox unavailable on this host")

    repo_res = subprocess.run(
        repo_plan.argv,
        cwd=REPO_ROOT,
        env=repo_plan.env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert repo_plan.sandboxed is True
    assert repo_res.returncode == 0, f"stdout={repo_res.stdout}\nstderr={repo_res.stderr}"

    worktree = tmp_path / "wt"
    subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "worktree",
            "add",
            "--detach",
            "--no-checkout",
            str(worktree),
            "HEAD",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        subprocess.run(
            [
                "git",
                "-C",
                str(worktree),
                "checkout",
                "HEAD",
                "--",
                "pyproject.toml",
                "uv.lock",
                "atlas",
                "tests/test_code_shell_policy.py",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        assert not (worktree / ".venv").exists()
        assert sys.prefix != sys.base_prefix

        wt_plan = build_shell_invocation(worktree, worktree, cmd, unsandboxed=False)
        assert wt_plan.sandboxed is True
        wt_res = subprocess.run(
            wt_plan.argv,
            cwd=worktree,
            env=wt_plan.env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert wt_res.returncode == 0, f"stdout={wt_res.stdout}\nstderr={wt_res.stderr}"
    finally:
        subprocess.run(
            ["git", "-C", str(REPO_ROOT), "worktree", "remove", "--force", str(worktree)],
            check=False,
            capture_output=True,
        )


def _init_repo_with_worktree(tmp_path: Path) -> tuple[Path, Path]:
    main_repo = tmp_path / "main-repo"
    main_repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=main_repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=main_repo, check=True)
    (main_repo / "app.py").write_text("x = 1\n")
    subprocess.run(["git", "add", "."], cwd=main_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=main_repo, check=True, capture_output=True)
    worktree = tmp_path / ".atlas-worktrees" / "main-repo-feat"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "-C", str(main_repo), "worktree", "add", "-b", "feat/x", str(worktree)],
        check=True,
        capture_output=True,
    )
    return main_repo, worktree


def test_build_shell_invocation_binds_worktree_git_common_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_repo, worktree = _init_repo_with_worktree(tmp_path)
    common_dir = (main_repo / ".git").resolve()

    def ok_run(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(cmd, returncode=0, stdout=b"", stderr=b"")

    reset_sandbox_probe_cache()
    monkeypatch.setattr(code_local_sandbox.sys, "platform", "linux")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_bwrap)
    monkeypatch.setattr(code_local_sandbox.subprocess, "run", ok_run)
    linux_plan = build_shell_invocation(worktree, worktree, "git status", unsandboxed=False)
    assert linux_plan.backend == "bwrap"
    assert ("--bind", str(common_dir), str(common_dir)) in zip(
        linux_plan.argv, linux_plan.argv[1:], linux_plan.argv[2:], strict=False
    )
    assert str(main_repo) not in linux_plan.argv

    monkeypatch.setattr(code_local_sandbox.sys, "platform", "darwin")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_seatbelt)
    mac_plan = build_shell_invocation(worktree, worktree, "git status", unsandboxed=False)
    assert mac_plan.backend == "seatbelt"
    assert f'(subpath "{common_dir}")' in mac_plan.argv[2]
    assert f'(subpath "{main_repo}")' not in mac_plan.argv[2]

    # Non-git .git pointer file must never be bound writable.
    fake_root = tmp_path / "fake-root"
    fake_target = tmp_path / "not-a-git-dir"
    fake_root.mkdir()
    fake_target.mkdir()
    (fake_root / ".git").write_text(f"gitdir: {fake_target}\n")
    monkeypatch.setattr(code_local_sandbox.sys, "platform", "linux")
    monkeypatch.setattr(code_local_sandbox.shutil, "which", _which_bwrap)
    fake_plan = build_shell_invocation(fake_root, fake_root, "ls", unsandboxed=False)
    assert str(fake_target) not in fake_plan.argv
    reset_sandbox_probe_cache()


def test_real_sandbox_commits_in_worktree_while_keeping_main_checkout_readonly(
    tmp_path: Path,
) -> None:
    reset_sandbox_probe_cache()
    main_repo, worktree = _init_repo_with_worktree(tmp_path)
    probe = build_shell_invocation(worktree, worktree, "true", unsandboxed=False)
    if not probe.sandboxed:
        pytest.skip("No OS sandbox available on this runner")

    (worktree / "app.py").write_text("x = 2\n")
    commit_plan = build_shell_invocation(
        worktree,
        worktree,
        "git add app.py && git commit -m 'update x'",
        unsandboxed=False,
    )
    res = subprocess.run(
        commit_plan.argv,
        cwd=worktree,
        env=commit_plan.env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"

    # Main checkout working tree must remain strictly read-only.
    escape_plan = build_shell_invocation(
        worktree,
        worktree,
        f"echo hacked > {main_repo / 'app.py'}",
        unsandboxed=False,
    )
    escape_res = subprocess.run(
        escape_plan.argv,
        cwd=worktree,
        env=escape_plan.env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert escape_res.returncode != 0
    assert (main_repo / "app.py").read_text() == "x = 1\n"
