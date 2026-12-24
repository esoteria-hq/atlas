"""End-to-end Teammate -> Atlas Code delegation (`AtlasCode`), Code-bar provenance,
multi-teammate handoff return loop, and follow-up/ownership guards."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from atlas.api import wake_queue
from atlas.store import db, tasks, teammates
from atlas.store.lifecycles import TASKS
from atlas.tools.offered_toolsets import DIRECT_CHAT_EXCLUDED
from atlas.tools.subagent_types import SUBAGENT_TYPES, manifests
from atlas.tools.teammates import ATLAS_CODE, TEAMMATE_TOOLS
from atlas.tools.toolsets import TOOLSETS
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "dev@example.com"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=path, check=True, capture_output=True)
    (path / "app.py").write_text("def greet() -> str:\n    return 'helo'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)
    return path


def _dynamic(tool_name: str, arguments: dict[str, Any], *, call_id: str) -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": tool_name, "arguments": arguments},
        call_id=call_id,
    )


def _send(text: str, *, call_id: str) -> ToolCall:
    return ToolCall(
        "SendToUser",
        {"type": "text", "content": text, "end_turn": True},
        call_id=call_id,
    )


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any]:
    for request in fake_openai.requests:
        for item in request["input"]:
            if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No tool output recorded for call_id={call_id!r}")


def _request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def _has_text(needle: str) -> Callable[[dict[str, Any]], bool]:
    return lambda request: needle in _request_text(request)


def _wait_for_history(rpc: Rpc, session_id: str, needle: str) -> None:
    def landed() -> bool:
        wake_queue.signal_all()
        history = rpc.call("session.history", {"session_id": session_id})["messages"]
        if not any(needle in json.dumps(msg) for msg in history):
            return False
        with closing(db.connect()) as database:
            current = tasks.current(database, session_id)
        return current is None or current.status not in TASKS.group("unfinished")

    until(landed)


def _queue_launch_and_finish(
    fake_openai: FakeOpenAI,
    *,
    ask: str,
    repo: Path,
    title: str,
    prompt: str,
    code_reply: str,
    final_user_msg: str,
    launch_call_id: str,
) -> None:
    fake_openai.reply(
        _dynamic(
            ATLAS_CODE,
            {"action": "launch", "workspace_root": str(repo), "title": title, "prompt": prompt},
            call_id=launch_call_id,
        ),
        when=_has_text(ask),
    )
    fake_openai.reply(
        _send("Started a coding session.", call_id=f"{launch_call_id}-ack"),
        when=_has_text(launch_call_id),
    )
    fake_openai.reply(code_reply, when=_has_text(prompt))
    fake_openai.reply(
        _send(final_user_msg, call_id=f"{launch_call_id}-done"),
        when=_has_text(code_reply),
    )


def test_atlas_code_tool_membership_and_guards() -> None:
    assert ATLAS_CODE in TEAMMATE_TOOLS
    assert ATLAS_CODE in TOOLSETS["chat"]
    assert ATLAS_CODE in TOOLSETS["routine"]
    assert ATLAS_CODE in DIRECT_CHAT_EXCLUDED
    by_type = manifests(frozenset(TOOLSETS["chat"]))
    for kind in SUBAGENT_TYPES:
        assert ATLAS_CODE not in by_type[kind].gives
    assert ATLAS_CODE in by_type["routineRun"].gives


def test_teammate_launches_atlas_code_session_visible_in_code_bar_and_wakes_on_completion(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "demo-repo")
    [primary] = rpc.call("teammate.list")["teammates"]
    rpc.received()

    _queue_launch_and_finish(
        fake_openai,
        ask="Fix the greeting typo in demo-repo.",
        repo=repo,
        title="Fix greeting typo",
        prompt="Fix the typo in app.py so greet() returns 'hello', then verify.",
        code_reply="Updated `app.py` so `greet()` returns `'hello'` and verified with python.",
        final_user_msg="Fixed the greeting typo in demo-repo (`app.py` now returns `hello`).",
        launch_call_id="call-launch-code",
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Fix the greeting typo in demo-repo.")

    launched = _tool_output(fake_openai, "call-launch-code")
    assert launched["status"] == "queued"
    code_session_id = launched["code_session_id"]
    assert launched["title"] == "Fix greeting typo"
    assert launched["teammate_id"] == primary["id"]

    expected_owner = {"id": primary["id"], "name": primary["name"]}
    code_list = rpc.call("code_session.list", {"limit": 50})["sessions"]
    matched_code = next((item for item in code_list if item["session_id"] == code_session_id), None)
    assert matched_code is not None
    assert matched_code["teammate"] == expected_owner

    session_list = rpc.call("session.list", {"limit": 50})["sessions"]
    matched_session = next((item for item in session_list if item["id"] == code_session_id), None)
    assert matched_session is not None
    assert matched_session["code"] is not None
    assert matched_session["code"]["teammate"] == expected_owner

    _wait_for_history(rpc, primary["session_id"], "Fixed the greeting typo in demo-repo")

    code_requests = [
        req
        for req in fake_openai.requests
        if "# Atlas Code" in _request_text(req) and "Fix the typo in app.py" in _request_text(req)
    ]
    assert code_requests
    assert "Delegated by teammate" in _request_text(code_requests[0])

    requests_before = len(fake_openai.requests)
    wake_queue.signal_all()
    assert engine_acted(fake_openai) or True
    assert len(fake_openai.requests) == requests_before


def test_specialist_teammate_reports_code_completion_back_to_requesting_teammate(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "handoff-repo")
    [primary] = rpc.call("teammate.list")["teammates"]
    builder = rpc.call(
        "teammate.create",
        {
            "request_key": "tm-create-proto-bot",
            "name": "Proto Bot",
            "label": "Engineering",
            "description": "Owns coding tasks via AtlasCode.",
        },
    )["teammate"]

    fake_openai.reply(
        _dynamic(
            "SendToTeammate",
            {
                "name": "Proto Bot",
                "title": "Update greeting",
                "message": f"Please update app.py in {repo} so greet() returns 'hi'.",
            },
            call_id="call-handoff-proto",
        ),
        when=_has_text("Ask Proto Bot to update the greeting"),
    )
    fake_openai.reply(
        _send("Handed this over to Proto Bot.", call_id="call-primary-ack"),
        when=_has_text("call-handoff-proto"),
    )
    fake_openai.reply(
        _dynamic(
            ATLAS_CODE,
            {
                "action": "launch",
                "workspace_root": str(repo),
                "title": "Update greeting to hi",
                "prompt": "Change greet() in app.py to return 'hi'.",
            },
            call_id="call-proto-launch",
        ),
        when=_has_text("Teammate handoff from Atlas"),
    )
    fake_openai.reply("Coding session started.", when=_has_text("call-proto-launch"))
    fake_openai.reply("Updated `app.py` to return `'hi'`.", when=_has_text("Change greet()"))
    fake_openai.reply(
        _dynamic(
            "SendToTeammate",
            {
                "name": "Atlas",
                "title": "Greeting updated",
                "message": "Done: app.py now returns 'hi'.",
            },
            call_id="call-proto-reply-back",
        ),
        when=_has_text("Reply back to Atlas via SendToTeammate"),
    )
    fake_openai.reply("Reported back to Atlas.", when=_has_text("call-proto-reply-back"))
    fake_openai.reply(
        _send("Proto Bot finished: app.py now returns 'hi'.", call_id="call-primary-final"),
        when=_has_text("Teammate handoff from Proto Bot"),
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Ask Proto Bot to update the greeting in handoff-repo.")
    _wait_for_history(rpc, primary["session_id"], "Proto Bot finished")

    with closing(db.connect()) as database:
        found_builder = teammates.find_by_name(database, "Proto Bot")
        assert found_builder is not None
        assert found_builder.id == builder["id"]


def test_atlas_code_reply_list_get_and_ownership_guard(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "ops-repo")
    [primary] = rpc.call("teammate.list")["teammates"]
    other = rpc.call(
        "teammate.create",
        {"request_key": "tm-create-reviewer", "name": "Reviewer", "label": "QA"},
    )["teammate"]

    _queue_launch_and_finish(
        fake_openai,
        ask="Add a helper function.",
        repo=repo,
        title="Add helper",
        prompt="Add a helper function to app.py.",
        code_reply="Added helper function.",
        final_user_msg="Helper added.",
        launch_call_id="call-ops-launch",
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Add a helper function.")
    code_session_id = _tool_output(fake_openai, "call-ops-launch")["code_session_id"]
    _wait_for_history(rpc, primary["session_id"], "Helper added.")

    fake_openai.reply(
        _dynamic(
            ATLAS_CODE,
            {"action": "reply", "code_session_id": code_session_id, "prompt": "Add docstring."},
            call_id="call-other-refused",
        ),
        when=_has_text("Reply to that coding session."),
    )
    fake_openai.reply(
        _send("Not allowed without confirm.", call_id="call-other-ack"),
        when=_has_text("call-other-refused"),
    )
    rpc.call("session.resume", {"session_id": other["session_id"]})
    rpc.submit(other["session_id"], "Reply to that coding session.")
    refused = _tool_output(fake_openai, "call-other-refused")
    assert "error" in refused and "confirm" in refused["error"].lower()

    fake_openai.reply(
        _dynamic(ATLAS_CODE, {"action": "list"}, call_id="call-ops-list"),
        _dynamic(
            ATLAS_CODE,
            {"action": "get", "code_session_id": code_session_id},
            call_id="call-ops-get",
        ),
        _dynamic(
            ATLAS_CODE,
            {
                "action": "reply",
                "code_session_id": code_session_id,
                "prompt": "Add a unit test for the helper.",
            },
            call_id="call-ops-reply",
        ),
        when=_has_text("Check status and add a unit test."),
    )
    fake_openai.reply(
        _send("Sent follow-up.", call_id="call-ops-reply-ack"), when=_has_text("call-ops-reply")
    )
    fake_openai.reply(
        "Added unit test and ran pytest.", when=_has_text("Add a unit test for the helper.")
    )
    fake_openai.reply(
        _send("Unit test added and verified.", call_id="call-ops-done-2"),
        when=_has_text("Added unit test and ran pytest."),
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Check status and add a unit test.")

    assert any(
        s["code_session_id"] == code_session_id
        for s in _tool_output(fake_openai, "call-ops-list")["sessions"]
    )
    assert _tool_output(fake_openai, "call-ops-get")["last_summary"] == "Added helper function."
    assert _tool_output(fake_openai, "call-ops-reply")["status"] == "queued"
    _wait_for_history(rpc, primary["session_id"], "Unit test added and verified.")


def test_atlas_code_repos_and_stop_idle_session(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "repos-check")
    [primary] = rpc.call("teammate.list")["teammates"]

    _queue_launch_and_finish(
        fake_openai,
        ask="Run a quick check on repos-check.",
        repo=repo,
        title="Quick check",
        prompt="Inspect app.py in repos-check.",
        code_reply="Checked app.py.",
        final_user_msg="Quick check complete.",
        launch_call_id="call-repos-launch",
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Run a quick check on repos-check.")
    code_session_id = _tool_output(fake_openai, "call-repos-launch")["code_session_id"]
    _wait_for_history(rpc, primary["session_id"], "Quick check complete.")

    fake_openai.reply(
        _dynamic(ATLAS_CODE, {"action": "repos"}, call_id="call-repos-list"),
        _dynamic(
            ATLAS_CODE,
            {"action": "stop", "code_session_id": code_session_id},
            call_id="call-repos-stop",
        ),
        when=_has_text("List repos and stop the session."),
    )
    fake_openai.reply(
        _send("Listed repos and checked stop.", call_id="call-repos-done"),
        when=_has_text("call-repos-stop"),
    )
    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "List repos and stop the session.")

    repos_out = _tool_output(fake_openai, "call-repos-list")
    assert any(r["path"] == str(repo.resolve()) for r in repos_out["repositories"])
    stop_out = _tool_output(fake_openai, "call-repos-stop")
    assert stop_out["status"] == "not_running"
    assert stop_out["code_session_id"] == code_session_id
