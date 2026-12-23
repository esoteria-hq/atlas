"""Tests for external harness mid-turn steering, follow-up queuing, and Fusion CodeAdvisor."""

from __future__ import annotations

import asyncio
import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.harness.code_external_harness import ExternalTurnDeps, maybe_stream_turn
from atlas.harness.control import RunControl
from atlas.harness.events import (
    CorrectionTaken,
    MessageComplete,
    MessageDelta,
    RunEvent,
    ToolComplete,
    ToolStart,
)
from atlas.node.handlers import NodeDispatcher
from atlas.store import code_sessions
from atlas.store.db import connect
from atlas.store.sessions import display_history
from atlas.tools.registry import CodeAdvisorPhase, CodeAdvisorReply
from tests.harness.external_harness_helpers import (
    NOW,
)
from tests.harness.external_harness_helpers import (
    init_git_repo as _init_git_repo,
)
from tests.harness.external_harness_helpers import (
    model_config as _model_config,
)
from tests.harness.external_harness_helpers import (
    patch_binary as _patch_binary,
)
from tests.harness.external_harness_helpers import (
    program_session as _program_session,
)
from tests.harness.external_harness_helpers import (
    setup_session as _setup_session,
)
from tests.harness.external_harness_helpers import (
    write_mock_cli as _write_mock_cli,
)

pytestmark = pytest.mark.anyio


def _steerable_acp_script(log_path: Path, *, exit_on_cancel: bool = False) -> str:
    return "\n".join(
        [
            "import json, sys",
            f"log_path = {str(log_path)!r}",
            f"exit_on_cancel = {exit_on_cancel!r}",
            "def send(obj): print(json.dumps(obj), flush=True)",
            "def res(rid, val): send({'jsonrpc': '2.0', 'id': rid, 'result': val})",
            "def log(obj):",
            '    with open(log_path, "a", encoding="utf-8") as fh:',
            '        fh.write(json.dumps(obj) + "\\n")',
            "def upd(text):",
            '    u = {"sessionUpdate": "agent_message_chunk",',
            '         "content": {"type": "text", "text": text}}',
            '    send({"jsonrpc": "2.0", "method": "session/update", "params": {"update": u}})',
            "pending_turn_id = None",
            "for raw in sys.stdin:",
            "    msg = json.loads(raw)",
            '    method, req_id = msg.get("method"), msg.get("id")',
            '    if method == "initialize":',
            '        res(req_id, {"protocolVersion": 1,',
            '                     "agentCapabilities": {"loadSession": True}})',
            '    elif method in ("session/new", "session/load"):',
            '        sid = msg["params"].get("sessionId") or "acp-sess-live"',
            '        log({"method": method, "sessionId": sid})',
            '        res(req_id, {"sessionId": sid})',
            '    elif method == "session/prompt":',
            '        text = msg["params"]["prompt"][0]["text"]',
            '        log({"method": method, "id": req_id, "text": text})',
            '        if "Switch to v2" in text:',
            '            upd("Done v2.")',
            '            res(req_id, {"stopReason": "end_turn"})',
            "        else:",
            '            upd("Working on v1...")',
            "            pending_turn_id = req_id",
            '    elif method == "session/cancel":',
            '        log({"method": method, "sessionId": msg["params"]["sessionId"]})',
            "        if exit_on_cancel:",
            "            break",
            "        if pending_turn_id is not None:",
            '            res(pending_turn_id, {"stopReason": "cancelled"})',
            "            pending_turn_id = None",
        ]
    )


def _steerable_pi_script(log_path: Path) -> str:
    return "\n".join(
        [
            "import json, sys",
            f"log_path = {str(log_path)!r}",
            "def send(obj): print(json.dumps(obj), flush=True)",
            "def log(obj):",
            '    with open(log_path, "a", encoding="utf-8") as fh:',
            '        fh.write(json.dumps(obj) + "\\n")',
            'send({"type": "session", "id": "pi-sess-live"})',
            "for raw in sys.stdin:",
            "    msg = json.loads(raw)",
            '    log({"type": msg.get("type"), "id": msg.get("id"), '
            '"message": msg.get("message")})',
            '    if msg.get("type") == "prompt":',
            '        text = msg.get("message", "")',
            '        if "Actually check tests" in text:',
            '            send({"type": "message_update", "assistantMessageEvent":',
            '                  {"type": "text_delta", "delta": "Checked tests."}})',
            '            send({"type": "agent_end"})',
            "        else:",
            '            send({"type": "message_update", "assistantMessageEvent":',
            '                  {"type": "text_delta", "delta": "Checking..."}})',
            '    elif msg.get("type") == "abort":',
            '        send({"type": "agent_end"})',
        ]
    )


async def test_acp_live_mid_turn_steering_continues_in_same_session(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    log_path = tmp_path / "acp_steer.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy-steer", _steerable_acp_script(log_path))
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-acp-steer", repo, harness="antigravity", approval_mode="auto")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-acp-steer", "Build v1", trigger="chat", toolset="code", surface="code")

        seen: list[RunEvent] = []
        sent_correction = None
        async for event in run.events:
            seen.append(event)
            if (
                isinstance(event, MessageDelta)
                and "Working on v1" in event.text
                and sent_correction is None
            ):
                sent_correction = run.control.correct("Switch to v2")

        assert sent_correction is not None
        mid = await asyncio.wait_for(sent_correction.taken, timeout=2.0)
        taken_events = [e for e in seen if isinstance(e, CorrectionTaken)]
        assert len(taken_events) == 1
        assert taken_events[0] == CorrectionTaken(mid, "Switch to v2")
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "complete"
        assert "Done v2." in final.text
        assert _program_session(conn, "s-acp-steer") == "acp-sess-live"

        history = display_history(conn, "s-acp-steer")
        roles = [m.role for m in history]
        assert roles == ["user", "assistant", "user", "assistant"]
        assert history[1].content == "Working on v1..."
        assert history[1].display_metadata.interrupted is True
        assert history[2].content == "Switch to v2"
        assert history[2].display_metadata.out_of_band is True
        assert history[3].content == "Done v2."
        await agent.aclose()

    records = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    session_opens = [r for r in records if r["method"] in ("session/new", "session/load")]
    assert len(session_opens) == 1 and session_opens[0]["method"] == "session/new"
    assert any(r["method"] == "session/cancel" for r in records)
    prompts = [r for r in records if r["method"] == "session/prompt"]
    assert [p["text"] for p in prompts] == ["Build v1", "Switch to v2"]


async def test_acp_steer_falls_back_to_session_load_when_process_exits_on_cancel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    log_path = tmp_path / "acp_steer_exit.jsonl"
    cli = _write_mock_cli(
        tmp_path / "mock-agy-exit", _steerable_acp_script(log_path, exit_on_cancel=True)
    )
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-acp-exit", repo, harness="antigravity", approval_mode="auto")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-acp-exit", "Build v1", trigger="chat", toolset="code", surface="code")

        seen: list[RunEvent] = []
        sent_correction = None
        async for event in run.events:
            seen.append(event)
            if (
                isinstance(event, MessageDelta)
                and "Working on v1" in event.text
                and sent_correction is None
            ):
                sent_correction = run.control.correct("Switch to v2")

        assert sent_correction is not None
        await asyncio.wait_for(sent_correction.taken, timeout=2.0)
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "complete"
        assert "Done v2." in final.text
        await agent.aclose()

    records = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    opens = [r["method"] for r in records if r["method"] in ("session/new", "session/load")]
    assert opens == ["session/new", "session/load"]


async def test_pi_rpc_live_mid_turn_steering_continues_in_same_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    log_path = tmp_path / "pi_steer.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-pi-steer", _steerable_pi_script(log_path))
    _patch_binary(monkeypatch, "pi", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-pi-steer", repo, harness="pi", approval_mode="auto")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-pi-steer", "Check app", trigger="chat", toolset="code", surface="code")

        seen: list[RunEvent] = []
        sent_correction = None
        async for event in run.events:
            seen.append(event)
            if (
                isinstance(event, MessageDelta)
                and "Checking..." in event.text
                and sent_correction is None
            ):
                sent_correction = run.control.correct("Actually check tests")

        assert sent_correction is not None
        mid = await asyncio.wait_for(sent_correction.taken, timeout=2.0)
        assert any(isinstance(e, CorrectionTaken) and e.message_id == mid for e in seen)
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "complete"
        assert "Checked tests." in final.text
        assert _program_session(conn, "s-pi-steer") == "pi-sess-live"
        await agent.aclose()

    records = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    assert [r["type"] for r in records] == ["prompt", "abort", "prompt"]
    assert records[2]["message"] == "Actually check tests"


async def test_claude_code_drains_queued_corrections_into_resumed_followup_turn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    log_path = tmp_path / "claude_queue.jsonl"
    cli = _write_mock_cli(
        tmp_path / "mock-claude-queue",
        "\n".join(
            [
                "import json, sys, time",
                "prompt = sys.stdin.read()",
                f'with open({str(log_path)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps({"argv": sys.argv[1:], "prompt": prompt}) + "\\n")',
                'print(json.dumps({"type": "system", "subtype": "init", '
                '"session_id": "cl-q-1"}), flush=True)',
                'if "--resume" in sys.argv:',
                '    text = "Added docstrings."',
                "else:",
                '    text = "First pass."',
                'ev = {"type": "content_block_delta", '
                '"delta": {"type": "text_delta", "text": text}}',
                'print(json.dumps({"type": "stream_event", "event": ev}), flush=True)',
                'if "--resume" not in sys.argv:',
                "    time.sleep(0.15)",
                'print(json.dumps({"type": "result", "subtype": "success", "session_id": "cl-q-1",',
                '      "is_error": False, "result": text}), flush=True)',
            ]
        ),
    )
    _patch_binary(monkeypatch, "claude", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-cl-q", repo, harness="claude_code", approval_mode="auto")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-cl-q", "Fix bug", trigger="chat", toolset="code", surface="code")

        seen: list[RunEvent] = []
        sent_correction = None
        async for event in run.events:
            seen.append(event)
            if (
                isinstance(event, MessageDelta)
                and "First pass." in event.text
                and sent_correction is None
            ):
                sent_correction = run.control.correct("Now add docstrings")

        assert sent_correction is not None
        mid = await asyncio.wait_for(sent_correction.taken, timeout=2.0)
        assert any(isinstance(e, CorrectionTaken) and e.message_id == mid for e in seen)
        deltas = "".join(e.text for e in seen if isinstance(e, MessageDelta))
        assert "First pass." in deltas and "Added docstrings." in deltas
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "complete"
        await agent.aclose()

    logged = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(logged) == 2
    assert "--resume" not in logged[0]["argv"]
    assert "--resume" in logged[1]["argv"] and "cl-q-1" in logged[1]["argv"]
    assert logged[1]["prompt"] == "Now add docstrings"


async def test_codex_drains_queued_corrections_into_resumed_followup_turn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    log_path = tmp_path / "codex_queue.jsonl"
    cli = _write_mock_cli(
        tmp_path / "mock-codex-queue",
        "\n".join(
            [
                "import json, sys, time",
                "prompt = sys.stdin.read()",
                f'with open({str(log_path)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps({"argv": sys.argv[1:], "prompt": prompt}) + "\\n")',
                'resumed = "resume" in sys.argv',
                "if not resumed:",
                '    print(json.dumps({"type": "thread.started", '
                '"thread_id": "thr-q-7"}), flush=True)',
                'text = "Followup done." if resumed else "Initial done."',
                'item = {"id": "m1", "type": "agent_message", "text": text}',
                'print(json.dumps({"type": "item.completed", "item": item}), flush=True)',
                "if not resumed:",
                "    time.sleep(0.15)",
                'print(json.dumps({"type": "turn.completed"}), flush=True)',
            ]
        ),
    )
    _patch_binary(monkeypatch, "codex", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-cx-q", repo, harness="codex", approval_mode="auto")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-cx-q", "Start task", trigger="chat", toolset="code", surface="code")

        seen: list[RunEvent] = []
        sent_correction = None
        async for event in run.events:
            seen.append(event)
            if (
                isinstance(event, MessageDelta)
                and "Initial done." in event.text
                and sent_correction is None
            ):
                sent_correction = run.control.correct("Also update README")

        assert sent_correction is not None
        await asyncio.wait_for(sent_correction.taken, timeout=2.0)
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "complete"
        await agent.aclose()

    logged = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(logged) == 2
    assert logged[0]["argv"][:3] == ["exec", "--json", "-C"]
    assert logged[1]["argv"][:4] == ["exec", "resume", "thr-q-7", "--json"]
    assert logged[1]["prompt"] == "Also update README"


async def test_remote_node_acp_steering_and_claude_followup_queuing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "remote-repo"
    _init_git_repo(repo)
    acp_log = tmp_path / "remote_acp_steer.jsonl"
    claude_log = tmp_path / "remote_claude_queue.jsonl"
    acp_cli = _write_mock_cli(tmp_path / "mock-r-agy", _steerable_acp_script(acp_log))
    claude_cli = _write_mock_cli(
        tmp_path / "mock-r-claude",
        "\n".join(
            [
                "import json, sys, time",
                "prompt = sys.stdin.read()",
                f'with open({str(claude_log)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps({"argv": sys.argv[1:], "prompt": prompt}) + "\\n")',
                'print(json.dumps({"type": "system", "subtype": "init", '
                '"session_id": "rcl-1"}), flush=True)',
                'text = "Remote followup." if "--resume" in sys.argv else "Remote first."',
                'ev = {"type": "content_block_delta", '
                '"delta": {"type": "text_delta", "text": text}}',
                'print(json.dumps({"type": "stream_event", "event": ev}), flush=True)',
                'if "--resume" not in sys.argv:',
                "    time.sleep(0.15)",
                'print(json.dumps({"type": "result", "subtype": "success", "session_id": "rcl-1",',
                '      "is_error": False, "result": text}), flush=True)',
            ]
        ),
    )
    bins = {"agy": acp_cli, "claude": claude_cli}

    def _find_remote(cmd: str) -> Path | None:
        return bins.get(cmd)

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _find_remote)
    dispatcher = NodeDispatcher(root=tmp_path)

    class _DirectNodeLine:
        async def ask(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
            return await dispatcher.dispatch(method, params)

    with closing(connect()) as conn:
        devices = Devices(conn, clock=lambda: NOW)
        devices.attach(
            "ssh-node-steer",
            name="Remote Box",
            platform="linux",
            connectors=("mac_commands",),
            line=_DirectNodeLine(),
            kind="node",
        )
        _setup_session(
            conn,
            "s-r-acp-steer",
            repo,
            harness="antigravity",
            approval_mode="auto",
            device_id="ssh-node-steer",
        )
        _setup_session(
            conn,
            "s-r-cl-queue",
            repo,
            harness="claude_code",
            approval_mode="auto",
            device_id="ssh-node-steer",
        )
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            devices=devices,
        )

        # Remote ACP live steering in same session.
        run1 = agent.run(
            "s-r-acp-steer", "Build v1", trigger="chat", toolset="code", surface="code"
        )
        seen1: list[RunEvent] = []
        corr1 = None
        async for ev in run1.events:
            seen1.append(ev)
            if isinstance(ev, MessageDelta) and "Working on v1" in ev.text and corr1 is None:
                corr1 = run1.control.correct("Switch to v2")
        assert corr1 is not None
        await asyncio.wait_for(corr1.taken, timeout=2.0)
        assert next(e for e in seen1 if isinstance(e, MessageComplete)).status == "complete"

        # Remote Claude follow-up queuing.
        run2 = agent.run("s-r-cl-queue", "First", trigger="chat", toolset="code", surface="code")
        seen2: list[RunEvent] = []
        corr2 = None
        async for ev in run2.events:
            seen2.append(ev)
            if isinstance(ev, MessageDelta) and "Remote first." in ev.text and corr2 is None:
                corr2 = run2.control.correct("Second")
        assert corr2 is not None
        await asyncio.wait_for(corr2.taken, timeout=2.0)
        assert next(e for e in seen2 if isinstance(e, MessageComplete)).status == "complete"

        await agent.aclose()
        await dispatcher.close_all()

    acp_records = [json.loads(ln) for ln in acp_log.read_text(encoding="utf-8").splitlines()]
    assert [r["method"] for r in acp_records if r["method"] in ("session/new", "session/load")] == [
        "session/new"
    ]
    assert any(r["method"] == "session/cancel" for r in acp_records)
    cl_records = [json.loads(ln) for ln in claude_log.read_text(encoding="utf-8").splitlines()]
    assert len(cl_records) == 2
    assert "--resume" in cl_records[1]["argv"] and "rcl-1" in cl_records[1]["argv"]


def _editing_claude_script(repo: Path, *, touch_file: bool) -> str:
    edit_line = (
        f'open({str(repo / "app.py")!r}, "w", encoding="utf-8").write("print(\'updated\')\\n")'
        if touch_file
        else "pass"
    )
    return "\n".join(
        [
            "import json, sys",
            "_ = sys.stdin.read()",
            edit_line,
            'print(json.dumps({"type": "system", "subtype": "init", '
            '"session_id": "cl-rev-1"}), flush=True)',
            'ev = {"type": "content_block_delta", '
            '"delta": {"type": "text_delta", "text": "Updated app.py."}}',
            'print(json.dumps({"type": "stream_event", "event": ev}), flush=True)',
            'print(json.dumps({"type": "result", "subtype": "success", "session_id": "cl-rev-1",',
            '      "is_error": False, "result": "Updated app.py."}), flush=True)',
        ]
    )


async def test_external_turn_runs_fusion_code_advisor_when_diff_and_advisor_enabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    cli = _write_mock_cli(
        tmp_path / "mock-claude-edit", _editing_claude_script(repo, touch_file=True)
    )
    _patch_binary(monkeypatch, "claude", cli)

    advisor_calls: list[tuple[str, str, CodeAdvisorPhase | None]] = []

    async def _fake_advisor(
        question: str,
        *,
        context_note: str = "",
        phase: CodeAdvisorPhase | None = None,
    ) -> CodeAdvisorReply:
        advisor_calls.append((question, context_note, phase))
        return CodeAdvisorReply(
            guidance="LGTM: app.py cleanly prints updated.",
            model="gpt-6-luna",
            effort="max",
            phase=phase,
            cross_family=True,
        )

    with closing(connect()) as conn:
        _setup_session(conn, "s-rev", repo, harness="claude_code", approval_mode="auto")
        code_sessions.set_advisor_model(conn, "s-rev", "auto", now=NOW.timestamp())
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        task = agent.admit("s-rev", "Update app.py", trigger="chat", toolset="code", surface="code")
        stream = maybe_stream_turn(
            conn,
            task,
            RunControl(),
            clock=lambda: NOW,
            deps=ExternalTurnDeps(ask_advisor=_fake_advisor),
        )
        assert stream is not None
        events = [ev async for ev in stream]

        assert len(advisor_calls) == 1
        assert advisor_calls[0][2] == "verify"
        assert "Claude Code" in advisor_calls[0][1]

        starts = [e for e in events if isinstance(e, ToolStart) and e.name == "CodeAdvisor"]
        completes = [e for e in events if isinstance(e, ToolComplete) and e.name == "CodeAdvisor"]
        assert len(starts) == 1
        assert len(completes) == 1 and completes[0].ok is True
        assert completes[0].detail is not None
        assert completes[0].detail["kind"] == "advisor"
        assert completes[0].detail["advisor_model"] == "gpt-6-luna"

        deltas = "".join(e.text for e in events if isinstance(e, MessageDelta))
        assert "Updated app.py." in deltas
        assert "LGTM: app.py cleanly prints updated." in deltas
        final = next(e for e in events if isinstance(e, MessageComplete))
        assert final.status == "complete"
        assert "LGTM: app.py cleanly prints updated." in final.text

        history = display_history(conn, "s-rev")
        assert any(
            m.role == "assistant" and "LGTM: app.py cleanly prints updated." in m.content
            for m in history
        )
        await agent.aclose()


async def test_external_turn_skips_fusion_advisor_when_no_diff_or_off_or_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    advisor_calls: list[str] = []

    async def _counting_advisor(
        question: str,
        *,
        context_note: str = "",
        phase: CodeAdvisorPhase | None = None,
    ) -> CodeAdvisorReply:
        del context_note
        advisor_calls.append(question)
        return CodeAdvisorReply(
            guidance="CodeAdvisor is currently unavailable: no key",
            model="gpt-6-luna",
            effort="max",
            phase=phase,
            cross_family=False,
        )

    cli_clean = _write_mock_cli(
        tmp_path / "mock-claude-clean", _editing_claude_script(repo, touch_file=False)
    )
    _patch_binary(monkeypatch, "claude", cli_clean)

    with closing(connect()) as conn:
        _setup_session(conn, "s-no-diff", repo, harness="claude_code", approval_mode="auto")
        code_sessions.set_advisor_model(conn, "s-no-diff", "auto", now=NOW.timestamp())
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        t1 = agent.admit(
            "s-no-diff", "Inspect only", trigger="chat", toolset="code", surface="code"
        )
        s1 = maybe_stream_turn(
            conn,
            t1,
            RunControl(),
            clock=lambda: NOW,
            deps=ExternalTurnDeps(ask_advisor=_counting_advisor),
        )
        assert s1 is not None
        e1 = [ev async for ev in s1]
        assert next(e for e in e1 if isinstance(e, MessageComplete)).status == "complete"
        assert advisor_calls == []

        cli_dirty = _write_mock_cli(
            tmp_path / "mock-claude-dirty", _editing_claude_script(repo, touch_file=True)
        )
        _patch_binary(monkeypatch, "claude", cli_dirty)

        _setup_session(conn, "s-off", repo, harness="claude_code", approval_mode="auto")
        code_sessions.set_advisor_model(conn, "s-off", "off", now=NOW.timestamp())
        t2 = agent.admit("s-off", "Edit with off", trigger="chat", toolset="code", surface="code")
        s2 = maybe_stream_turn(
            conn,
            t2,
            RunControl(),
            clock=lambda: NOW,
            deps=ExternalTurnDeps(ask_advisor=_counting_advisor),
        )
        assert s2 is not None
        e2 = [ev async for ev in s2]
        assert next(e for e in e2 if isinstance(e, MessageComplete)).status == "complete"
        assert advisor_calls == []

        _setup_session(conn, "s-unavail", repo, harness="claude_code", approval_mode="auto")
        code_sessions.set_advisor_model(conn, "s-unavail", "auto", now=NOW.timestamp())
        t3 = agent.admit(
            "s-unavail", "Edit unavail", trigger="chat", toolset="code", surface="code"
        )
        s3 = maybe_stream_turn(
            conn,
            t3,
            RunControl(),
            clock=lambda: NOW,
            deps=ExternalTurnDeps(ask_advisor=_counting_advisor),
        )
        assert s3 is not None
        e3 = [ev async for ev in s3]
        assert len(advisor_calls) == 1
        final3 = next(e for e in e3 if isinstance(e, MessageComplete))
        assert final3.status == "complete"
        assert "Updated app.py." in final3.text
        assert "currently unavailable" not in final3.text
        await agent.aclose()
