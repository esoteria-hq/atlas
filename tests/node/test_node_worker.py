"""Tests for the headless `atlas node` CLI, dispatcher, and real `/device` WebSocket worker."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import os
import shutil
import socket
import stat
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from atlas import cli, connect_command, profile_tokens
from atlas.api import auth
from atlas.api.app import create_app
from atlas.devices.devices import Devices, Refused
from atlas.node.command import add_command, load_or_create_node_id, resolve_node_config
from atlas.node.worker import NodeConfig, device_ws_url, run_node
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Atlas Test",
        "GIT_AUTHOR_EMAIL": "atlas@example.com",
        "GIT_COMMITTER_NAME": "Atlas Test",
        "GIT_COMMITTER_EMAIL": "atlas@example.com",
    }
    done = subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True, shell=False
    )
    return done.stdout.strip()


def _make_git_repo(folder: Path, *, origin: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    _git(folder, "init", "-q", "-b", "main")
    _git(folder, "config", "user.name", "Atlas Test")
    _git(folder, "config", "user.email", "atlas@example.com")
    (folder / "hello.py").write_text("alpha = 1\nbeta = 2\ngamma = 3\n", encoding="utf-8")
    (folder / "AGENTS.md").write_text("# Repo Instructions\nBe neat.\n", encoding="utf-8")
    skill_dir = folder / ".atlas" / "skills" / "verify-demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: verify-demo\ndescription: Demo verification skill\n---\n# Demo\nRun tests.\n",
        encoding="utf-8",
    )
    (skill_dir / "checklist.md").write_text("- item 1\n", encoding="utf-8")
    if origin is not None:
        _git(folder, "remote", "add", "origin", origin)
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "initial")
    return folder.resolve()


class _NoSignalServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:
        return None


@contextlib.asynccontextmanager
async def _loopback_engine(fake_openai: FakeOpenAI) -> AsyncGenerator[tuple[str, Devices, Any]]:
    """Start a real FastAPI + uvicorn engine on 127.0.0.1:<ephemeral>."""
    app = create_app(openai=fake_openai.client())
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen(16)

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = _NoSignalServer(config)
    serve_task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        deadline = time.monotonic() + HANG_GUARD
        while not server.started:
            assert time.monotonic() < deadline, "uvicorn loopback server did not start"
            await asyncio.sleep(0.02)
        found_devices = _extract_devices(app)
        yield f"http://127.0.0.1:{port}", found_devices, app
    finally:
        server.should_exit = True
        await asyncio.wait_for(serve_task, timeout=HANG_GUARD)
        sock.close()


def _extract_devices(app: Any) -> Devices:
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None or getattr(endpoint, "__name__", "") != "device_line":
            continue
        for cell in endpoint.__closure__ or ():
            val = cell.cell_contents
            if isinstance(val, Devices):
                return val
    raise AssertionError("Could not locate Devices on FastAPI app")


def test_cli_registers_node_and_resolves_config(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli.COMMAND_MODULES["node"] == ("atlas.node.command", "add_command")

    parser = argparse.ArgumentParser(prog="atlas")
    sub = parser.add_subparsers(dest="command", required=True)
    add_command(sub)

    # 1. Connect code resolution + persisted private node-id.
    encoded = connect_command.code("http://127.0.0.1:8700", "tok-from-code")
    args = parser.parse_args(["node", "--connect-code", encoded, "--name", "GPU Box", "--once"])
    cfg = resolve_node_config(args)
    assert cfg.server_url == "http://127.0.0.1:8700"
    assert cfg.token == "tok-from-code"
    assert cfg.name == "GPU Box"
    assert cfg.once is True
    assert cfg.device_id.startswith("node-")
    id_file = isolated_home / "node-id"
    assert id_file.exists()
    if sys.platform != "win32":
        assert stat.S_IMODE(id_file.stat().st_mode) == 0o600
    assert load_or_create_node_id() == cfg.device_id

    # 2. --token-stdin reads bearer token from stdin (never argv).
    monkeypatch.setattr(sys, "stdin", io.StringIO("stdin-secret-token\n"))
    args2 = parser.parse_args(
        ["node", "--server", "http://127.0.0.1:9999/", "--token-stdin", "--device-id", "node-abc"]
    )
    cfg2 = resolve_node_config(args2)
    assert cfg2.server_url == "http://127.0.0.1:9999"
    assert cfg2.token == "stdin-secret-token"
    assert cfg2.device_id == "node-abc"

    # 3. Environment variable fallback.
    monkeypatch.setenv("ATLAS_NODE_SERVER", "https://atlas.example.com")
    monkeypatch.setenv("ATLAS_NODE_TOKEN", "env-secret-token")
    args3 = parser.parse_args(["node"])
    cfg3 = resolve_node_config(args3)
    assert cfg3.server_url == "https://atlas.example.com"
    assert cfg3.token == "env-secret-token"
    assert device_ws_url(cfg3.server_url) == "wss://atlas.example.com/device"


async def _verify_file_and_shell_methods(
    ask: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]], ws_str: str
) -> None:
    written = await ask(
        "code.write",
        {"workspace": ws_str, "path": "notes/test.txt", "content": "line1\nline2\n"},
    )
    assert written["created"] is True and written["path"] == "notes/test.txt"

    read_res = await ask(
        "code.read", {"workspace": ws_str, "path": "notes/test.txt", "start_line": 1}
    )
    assert read_res["total_lines"] == 2
    first_anchor = read_res["content"].splitlines()[0].split("|", 1)[0]

    edited_hl = await ask(
        "code.edit",
        {
            "workspace": ws_str,
            "path": "notes/test.txt",
            "edits": [{"op": "replace", "start_ref": first_anchor, "content": "LINE_ONE"}],
        },
    )
    assert edited_hl["strategy"] == "hashline"

    edited_exact = await ask(
        "code.edit",
        {
            "workspace": ws_str,
            "path": "notes/test.txt",
            "old_string": "line2",
            "new_string": "LINE_TWO",
        },
    )
    assert edited_exact["strategy"] == "exact"

    grepped = await ask("code.grep", {"workspace": ws_str, "pattern": "LINE_ONE"})
    assert grepped["total_matches"] == 1 and grepped["matches"][0]["path"] == "notes/test.txt"
    globbed = await ask("code.glob", {"workspace": ws_str, "pattern": "*.py"})
    assert "hello.py" in globbed["files"]

    with pytest.raises(Refused) as escaped:
        await ask("code.read", {"workspace": ws_str, "path": "../outside.txt"})
    assert escaped.value.code == "off_limits"

    with pytest.raises(Refused) as missing:
        await ask("code.read", {"workspace": ws_str, "path": "no-such-file.txt"})
    assert missing.value.code == "not_found"

    sh_fg = await ask(
        "code.shell", {"workspace": ws_str, "command": "printf 'hello-node'", "seconds": 15}
    )
    assert sh_fg["exit_code"] == 0 and "hello-node" in sh_fg["output"]

    sh_bg = await ask(
        "code.shell",
        {
            "workspace": ws_str,
            "command": "echo bg-started; sleep 30",
            "seconds": 1,
            "background": True,
        },
    )
    assert sh_bg["running"] is True
    job_id = str(sh_bg["job_id"])
    sh_chk = await ask(
        "code.shell_check", {"job_id": job_id, "seconds": 2, "pattern": "bg-started"}
    )
    assert "bg-started" in sh_chk["output"]
    assert (await ask("code.shell_stop", {"job_id": job_id}))["stopped"] is True


async def _verify_git_and_skills_methods(
    ask: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]], ws_str: str
) -> None:
    gctx = await ask("code.git_context", {"workspace": ws_str})
    assert gctx["branch"] == "main" and "AGENTS.md" in gctx["instruction_files"]
    assert (await ask("code.git_status", {"workspace": ws_str}))["dirty"] is True
    gdiff = await ask(
        "code.git_diff", {"workspace": ws_str, "path": "notes/test.txt", "staged": False}
    )
    assert "LINE_ONE" in gdiff["diff"]
    assert "main" in (await ask("code.git_worktrees", {"workspace": ws_str}))["branches"]
    staged = await ask(
        "code.git_action", {"workspace": ws_str, "action": "stage", "paths": ["notes/test.txt"]}
    )
    assert staged["ok"] is True
    committed = await ask(
        "code.git_action", {"workspace": ws_str, "action": "commit", "message": "add notes"}
    )
    assert committed["ok"] is True and committed["commit_sha"]

    sk_list = await ask("code.skills", {"workspace": ws_str, "action": "list"})
    assert sk_list["total_skills"] == 1 and sk_list["categories"][0]["name"] == "verification"
    sk_cat = await ask(
        "code.skills", {"workspace": ws_str, "action": "list", "category": "verification"}
    )
    assert sk_cat["skills"][0]["name"] == "verify-demo"
    sk_read = await ask(
        "code.skills", {"workspace": ws_str, "action": "read", "name": "verify-demo"}
    )
    assert "Run tests." in sk_read["content"] and "checklist.md" in sk_read["sibling_files"]


async def _verify_parity_and_discovery_methods(
    ask: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]], repo: Path
) -> None:
    ws_str = str(repo)
    tree_sha = (await ask("code.checkpoint_snapshot", {"workspace": ws_str}))["tree_sha"]
    assert isinstance(tree_sha, str) and len(tree_sha) == 40

    (repo / "hello.py").write_text("alpha = 999\n", encoding="utf-8")
    (repo / "extra_untracked.txt").write_text("temp\n", encoding="utf-8")
    diff_snap = await ask("code.diff_snapshot", {"workspace": ws_str})
    assert diff_snap["branch"] == "main"
    assert "alpha = 999" in diff_snap["diff"] and "extra_untracked.txt" in diff_snap["diff"]

    restored = await ask("code.checkpoint_restore", {"workspace": ws_str, "tree_sha": tree_sha})
    assert "Restored" in restored["summary"]
    assert "alpha = 1" in (repo / "hello.py").read_text(encoding="utf-8")
    assert not (repo / "extra_untracked.txt").exists()

    seg1 = await ask(
        "code.archive_segment",
        {"workspace": ws_str, "lines": ['{"id":1,"role":"user","content":"hi"}']},
    )
    assert seg1["path"] == ".atlas-code/transcripts/segment-001.jsonl"
    seg2 = await ask(
        "code.archive_segment",
        {"workspace": ws_str, "lines": ['{"id":2,"role":"assistant","content":"yo"}']},
    )
    assert seg2["path"] == ".atlas-code/transcripts/segment-002.jsonl"

    wt = await ask(
        "code.worktree_create",
        {"workspace": ws_str, "description": "isolated check", "token": "abc12345"},
    )
    assert await asyncio.to_thread(os.path.isdir, wt["worktree_path"])
    wt_final = await ask("code.worktree_finalize", wt)
    assert wt_final["changed"] is False and wt_final["cleaned"] is True

    if shutil.which("node") or shutil.which("bun"):
        script_res = await ask(
            "code.script",
            {
                "workspace": ws_str,
                "code": "const r = await read('hello.py'); return r.total_lines;",
                "allow_mutations": False,
                "seconds": 15,
            },
        )
        assert script_res["ok"] is True and script_res["output"].strip() == "3"

    projects = await ask("coding.projects", {})
    assert len(projects["folders"]) == 1
    assert projects["folders"][0]["path"] == "~/projects/demo-app"
    assert projects["folders"][0]["origin"] == {"kind": "github", "repo": "acme/demo"}

    checked = await ask("coding.check", {"commands": ["git", "definitely-not-a-real-atlas-bin"]})
    assert checked["installed"]["git"] is True
    assert checked["installed"]["definitely-not-a-real-atlas-bin"] is False


async def test_real_loopback_node_executes_all_code_methods(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    repo = _make_git_repo(
        fake_home / "projects" / "demo-app", origin="git@github.com:acme/demo.git"
    )
    assert _make_git_repo(tmp_path / "outside-home-repo").is_dir()

    auth.save_token("primary-token")
    _, node_token = profile_tokens.create_device_token("Loopback Node")

    async with _loopback_engine(fake_openai) as (server_url, devices, _app):
        stop = asyncio.Event()
        cfg = NodeConfig(
            server_url=server_url,
            token=node_token,
            device_id="node-loopback-1",
            name="Loopback Linux Box",
            root=fake_home / "projects",
            once=True,
        )
        worker_task = asyncio.create_task(run_node(cfg, stop_event=stop))
        try:
            deadline = time.monotonic() + HANG_GUARD
            while cfg.device_id not in devices.on_line():
                assert time.monotonic() < deadline, "loopback node did not connect"
                await asyncio.sleep(0.02)
            assert any(
                d.device_id == cfg.device_id and d.kind == "node"
                for d in devices.connected_code_devices()
            )

            async def ask(method: str, params: dict[str, Any]) -> dict[str, Any]:
                ans = await devices.ask(
                    "mac_commands", method, params, within_s=20.0, device_id=cfg.device_id
                )
                return ans.result

            await _verify_file_and_shell_methods(ask, str(repo))
            await _verify_git_and_skills_methods(ask, str(repo))
            await _verify_parity_and_discovery_methods(ask, repo)
        finally:
            stop.set()
            assert await asyncio.wait_for(worker_task, timeout=HANG_GUARD) == 0


async def test_node_cancel_and_1008_signout_and_backoff(
    tmp_path: Path,
    fake_openai: FakeOpenAI,
) -> None:
    repo = _make_git_repo(tmp_path / "cancel-repo")
    auth.save_token("primary-token")
    _, node_token = profile_tokens.create_device_token("Cancel Node")

    async with _loopback_engine(fake_openai) as (server_url, devices, _app):
        stop = asyncio.Event()
        cfg = NodeConfig(
            server_url=server_url,
            token=node_token,
            device_id="node-cancel-1",
            name="Cancel Box",
            once=False,
        )
        worker_task = asyncio.create_task(run_node(cfg, stop_event=stop))
        try:
            deadline = time.monotonic() + HANG_GUARD
            while cfg.device_id not in devices.on_line():
                assert time.monotonic() < deadline, "cancel node did not connect"
                await asyncio.sleep(0.02)

            # Trigger an ask that gets cancelled quickly via stopped Event -> DeviceCancel sent.
            cancel_flag = asyncio.Event()
            ask_task = asyncio.create_task(
                devices.ask(
                    "mac_commands",
                    "code.shell",
                    {"workspace": str(repo), "command": "sleep 20", "seconds": 20},
                    within_s=20.0,
                    device_id=cfg.device_id,
                    stopped=cancel_flag,
                )
            )
            await asyncio.sleep(0.15)
            cancel_flag.set()
            with pytest.raises(Exception, match="Stopped waiting"):
                await ask_task

            # Sign out this device token -> server closes socket with 1008 -> node stops cleanly
            # WITHOUT reconnecting even though once=False!
            import httpx

            async with httpx.AsyncClient() as http_client:
                resp = await http_client.post(
                    f"{server_url}/account/sign-out",
                    headers={"Authorization": f"Bearer {node_token}"},
                )
                assert resp.status_code == 200

            rc = await asyncio.wait_for(worker_task, timeout=HANG_GUARD)
            assert rc == 0
        finally:
            stop.set()
            if not worker_task.done():
                worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker_task

    # Verify exponential backoff progression (1 -> 2 -> 4 -> 8 -> 16 -> 30 -> 30) with fake wait.
    delays: list[float] = []
    stop_backoff = asyncio.Event()

    async def fake_wait(seconds: float) -> None:
        delays.append(seconds)
        if len(delays) >= 7:
            stop_backoff.set()

    unreachable = NodeConfig(
        server_url="http://127.0.0.1:1",
        token="unused",
        device_id="node-backoff",
        name="Backoff",
        once=False,
    )
    rc_backoff = await run_node(unreachable, stop_event=stop_backoff, wait=fake_wait)
    assert rc_backoff == 0
    assert delays == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0]


async def test_loopback_node_external_harness_lifecycle_and_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
) -> None:
    import json

    from atlas import config_coding_agents

    repo = _make_git_repo(tmp_path / "ext-repo")
    cancel_flag = tmp_path / "remote_cancelled.txt"
    mock_bin = tmp_path / "mock-node-acp"
    mock_bin.write_text(
        f"#!{sys.executable}\n"
        + "\n".join(
            [
                "import json, sys",
                "def send(obj): print(json.dumps(obj), flush=True)",
                "for raw in sys.stdin:",
                "    msg = json.loads(raw)",
                '    method, req_id = msg.get("method"), msg.get("id")',
                '    if method == "initialize":',
                '        send({"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": 1,',
                '              "agentCapabilities": {}}})',
                '    elif method == "session/new":',
                '        send({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": "r-1"}})',
                '    elif method == "session/cancel":',
                f'        with open({str(cancel_flag)!r}, "w", encoding="utf-8") as fh:',
                '            fh.write(msg["params"]["sessionId"])',
                "        break",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    mock_bin.chmod(mock_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def _find_agy(cmd: str) -> Path | None:
        return mock_bin if cmd == "agy" else None

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _find_agy)

    auth.save_token("primary-token")
    _, node_token = profile_tokens.create_device_token("Ext Node")

    async with _loopback_engine(fake_openai) as (server_url, devices, _app):
        stop = asyncio.Event()
        cfg = NodeConfig(
            server_url=server_url,
            token=node_token,
            device_id="node-ext-1",
            name="Ext Box",
            once=True,
        )
        worker_task = asyncio.create_task(run_node(cfg, stop_event=stop))
        try:
            deadline = time.monotonic() + HANG_GUARD
            while cfg.device_id not in devices.on_line():
                assert time.monotonic() < deadline, "ext node did not connect"
                await asyncio.sleep(0.02)

            async def ask(method: str, params: dict[str, Any]) -> dict[str, Any]:
                ans = await devices.ask(
                    "mac_commands", method, params, within_s=15.0, device_id=cfg.device_id
                )
                return ans.result

            with pytest.raises(Refused) as missing:
                await ask(
                    "code.external_start",
                    {
                        "workspace": str(repo),
                        "harness_id": "codex",
                        "harness_name": "Codex",
                        "kind": "codex",
                        "command": "codex",
                        "prompt": "hi",
                        "approval_mode": "ask",
                    },
                )
            assert missing.value.code == "not_found"

            started = await ask(
                "code.external_start",
                {
                    "workspace": str(repo),
                    "harness_id": "antigravity",
                    "harness_name": "Antigravity",
                    "kind": "acp",
                    "command": "agy",
                    "args": ["acp"],
                    "prompt": "hello",
                    "approval_mode": "ask",
                },
            )
            job_id = str(started["job_id"])
            assert started["running"] is True

            polled = await ask(
                "code.external_poll", {"job_id": job_id, "cursor": 0, "seconds": 5.0}
            )
            assert len(polled["lines"]) >= 1
            init_resp = json.loads(polled["lines"][0])
            assert init_resp["id"] == "init-1"

            new_req = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "sess-1",
                    "method": "session/new",
                    "params": {"cwd": str(repo), "mcpServers": []},
                }
            )
            written = await ask("code.external_stdin", {"job_id": job_id, "lines": [new_req]})
            assert written["written"] == 1

            polled2 = await ask(
                "code.external_poll",
                {"job_id": job_id, "cursor": polled["next_cursor"], "seconds": 5.0},
            )
            sess_resp = json.loads(polled2["lines"][0])
            assert sess_resp["result"]["sessionId"] == "r-1"

            cancel_line = json.dumps(
                {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "r-1"}}
            )
            stopped = await ask(
                "code.external_stop", {"job_id": job_id, "cancel_lines": [cancel_line]}
            )
            assert stopped["stopped"] is True
            assert cancel_flag.read_text(encoding="utf-8") == "r-1"
        finally:
            stop.set()
            assert await asyncio.wait_for(worker_task, timeout=HANG_GUARD) == 0
