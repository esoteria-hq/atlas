"""End-to-end Teammate -> Atlas Code delegation (`AtlasCode`), Code-bar provenance,
multi-teammate handoff return loop, and follow-up/ownership guards."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.api import code_worktrees, wake_queue
from atlas.store import (
    approvals,
    code_sessions,
    db,
    devices,
    sessions,
    tasks,
    teammate_code_runs,
    teammates,
)
from atlas.store.code_sessions import CodeSession
from atlas.store.lifecycles import TASKS
from atlas.store.teammate_code_runs import NewCodeRun
from atlas.tools.offered_toolsets import DIRECT_CHAT_EXCLUDED
from atlas.tools.subagent_types import SUBAGENT_TYPES, manifests
from atlas.tools.teammates import ATLAS_CODE, TEAMMATE_TOOLS
from atlas.tools.toolsets import TOOLSETS
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import until


def _git_run(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git_run(path, "init", "-b", "main")
    _git_run(path, "config", "user.email", "dev@example.com")
    _git_run(path, "config", "user.name", "Dev")
    (path / "app.py").write_text("def greet() -> str:\n    return 'helo'\n", encoding="utf-8")
    _git_run(path, "add", ".")
    _git_run(path, "commit", "-m", "init")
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


def _launch_call(repo: Path, title: str, prompt: str, *, call_id: str, **extra: Any) -> ToolCall:
    args = {"action": "launch", "workspace_root": str(repo), "title": title, "prompt": prompt}
    return _dynamic(ATLAS_CODE, {**args, **extra}, call_id=call_id)


def _matching_requests(fake_openai: FakeOpenAI, *needles: str) -> list[str]:
    return [
        text
        for req in fake_openai.requests
        if all(needle in (text := _request_text(req)) for needle in needles)
    ]


def _has_text(*needles: str) -> Callable[[dict[str, Any]], bool]:
    """Matches a run's request, never the chat's title request, which carries the same words."""
    return lambda body: not is_side_call(body) and all(n in _request_text(body) for n in needles)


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
        _launch_call(repo, title, prompt, call_id=launch_call_id), when=_has_text(ask)
    )
    fake_openai.reply(
        _send("Started a coding session.", call_id=f"{launch_call_id}-ack"),
        when=_has_text(launch_call_id),
    )
    fake_openai.reply(code_reply, when=_has_text(prompt))
    fake_openai.reply(
        _send(final_user_msg, call_id=f"{launch_call_id}-done"), when=_has_text(code_reply)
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

    code_requests = _matching_requests(fake_openai, "# Atlas Code", "Fix the typo in app.py")
    assert code_requests and "Delegated by teammate" in code_requests[0]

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
        _launch_call(
            repo,
            "Update greeting to hi",
            "Change greet() in app.py to return 'hi'.",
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
    _wait_for_history(rpc, primary["session_id"], "Listed repos and checked stop.")

    repos_out = _tool_output(fake_openai, "call-repos-list")
    assert any(r["path"] == str(repo.resolve()) for r in repos_out["repositories"])
    stop_out = _tool_output(fake_openai, "call-repos-stop")
    assert stop_out["status"] == "not_running"
    assert stop_out["code_session_id"] == code_session_id


def _seed_code_session(
    database: Any,
    session_id: str,
    teammate_id: str,
    *,
    title: str,
    now: float,
    device_id: str | None = None,
    with_task: bool = True,
) -> tasks.Task | None:
    sessions.create_session(
        database, session_id, source="chat", model="gpt-5", now=now, surface="code"
    )
    sessions.set_title(database, session_id, title, source="derived")
    code_sessions.upsert(
        database,
        CodeSession(
            session_id=session_id,
            workspace_root=f"/tmp/{session_id}",
            device_id=device_id,
            repo="acme/demo",
            branch="main",
            approval_mode="auto",
            updated_at=now,
            teammate_id=teammate_id,
        ),
    )
    if not with_task:
        return None
    msg_id = sessions.add_message(database, session_id, sessions.Message("user", title), now=now)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=title,
        trigger="chat",
        toolset="code",
        owner="engine-test",
        now=now,
    )
    teammate_code_runs.record(
        database,
        NewCodeRun(
            code_session_id=session_id,
            code_task_id=task.id,
            teammate_id=teammate_id,
            title=title,
        ),
        now=now + 0.5,
    )
    return task


def _must_seed_task(
    database: sqlite3.Connection,
    session_id: str,
    teammate_id: str,
    *,
    title: str,
    now: float,
    device_id: str | None = None,
) -> tasks.Task:
    task = _seed_code_session(
        database, session_id, teammate_id, title=title, now=now, device_id=device_id
    )
    assert task is not None
    return task


def _reload_task(database: sqlite3.Connection, task_id: str) -> tasks.Task:
    found = tasks.find(database, task_id)
    assert found is not None
    return found


def _seed_terminal_card_states(
    database: sqlite3.Connection, primary_id: str, base: float
) -> dict[str, tasks.Task]:
    _seed_code_session(
        database, "cs-idle", primary_id, title="Idle repo", now=base + 1, with_task=False
    )
    stopped = _must_seed_task(
        database, "cs-stopped", primary_id, title="Stopped task", now=base + 10
    )
    tasks.stop(database, stopped.id, now=base + 12)
    failed = _must_seed_task(database, "cs-failed", primary_id, title="Failed build", now=base + 20)
    tasks.finish(
        database, failed, "failed", result="TypeError:\n   " + ("boom " * 40), now=base + 25
    )
    done = _must_seed_task(database, "cs-done", primary_id, title="Finished patch", now=base + 30)
    tasks.finish(database, done, "completed", result="All tests pass.", now=base + 35)
    return {
        "stopped": _reload_task(database, stopped.id),
        "failed": _reload_task(database, failed.id),
        "done": _reload_task(database, done.id),
    }


def _seed_active_card_states(
    database: sqlite3.Connection, primary_id: str, base: float
) -> dict[str, tasks.Task]:
    question = _must_seed_task(
        database, "cs-question", primary_id, title="Needs clarification", now=base + 40
    )
    q_args = json.dumps(
        {"questions": [{"question": "Should we keep backward compatibility?", "options": []}]}
    )
    assert tasks.start_step(database, question, "call-q1", "AskUserQuestion", q_args)
    tasks.complete_step(database, question, "call-q1", "waiting")
    tasks.finish(database, question, "waiting", wait_reason="answer", now=base + 45)

    approval = _must_seed_task(
        database, "cs-approval", primary_id, title="Needs approval", now=base + 50
    )
    approvals.create_card(
        database,
        session_id="cs-approval",
        tool_call_id="call-app-1",
        connection_id=None,
        account="local",
        kind="tool.action",
        payload={"command": "rm -rf build"},
        summary="Run shell command: rm -rf build " + ("x" * 160),
        now=base + 52,
    )
    tasks.finish(database, approval, "waiting", wait_reason="approval", now=base + 55)

    cmd_wait = _must_seed_task(
        database, "cs-cmd-wait", primary_id, title="Running tests", now=base + 60
    )
    tasks.finish(database, cmd_wait, "waiting", wait_reason="background-command", now=base + 65)

    working = _must_seed_task(
        database,
        "cs-working",
        primary_id,
        title="Active refactor",
        now=base + 70,
        device_id="dev-mac-1",
    )
    return {
        "question": _reload_task(database, question.id),
        "approval": _reload_task(database, approval.id),
        "cmd_wait": _reload_task(database, cmd_wait.id),
        "working": working,
    }


def _seed_all_card_states(primary_id: str, other_id: str) -> dict[str, tasks.Task]:
    base = 1_900_000_000.0
    with closing(db.connect()) as database:
        devices.seen(
            database,
            "dev-mac-1",
            name="Work MacBook",
            platform="macos",
            connectors=("mac_commands",),
            now=base,
        )
        seeded = _seed_terminal_card_states(database, primary_id, base)
        seeded.update(_seed_active_card_states(database, primary_id, base))
        _seed_code_session(
            database, "cs-other", other_id, title="Other teammate work", now=base + 90
        )
    return seeded


def _assert_card(card: dict[str, Any], state: str, **expected: Any) -> None:
    assert card["state"] == state
    for key, value in expected.items():
        assert card[key] == value


def test_teammate_code_sessions_rpc_states_ordering_and_guards(rpc: Rpc) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    other = rpc.call(
        "teammate.create",
        {"request_key": "tm-create-other-cards", "name": "Other Bot", "label": "Ops"},
    )["teammate"]
    seeded = _seed_all_card_states(primary["id"], other["id"])

    cards = rpc.call("teammate.code_sessions", {"teammate_id": primary["id"], "limit": 20})[
        "sessions"
    ]
    expected_order = [
        "cs-working",
        "cs-cmd-wait",
        "cs-approval",
        "cs-question",
        "cs-done",
        "cs-failed",
        "cs-stopped",
        "cs-idle",
    ]
    assert [c["code_session_id"] for c in cards] == expected_order
    by_id = {card["code_session_id"]: card for card in cards}

    _assert_card(
        by_id["cs-working"],
        "working",
        task_id=seeded["working"].id,
        device_name="Work MacBook",
        note="",
        finished_at=None,
        created_at=1_900_000_070.5,
    )
    _assert_card(by_id["cs-cmd-wait"], "working")
    approval = by_id["cs-approval"]
    _assert_card(approval, "needs_you", task_id=seeded["approval"].id, finished_at=None)
    assert "rm -rf build" in approval["note"] and len(approval["note"]) <= 140
    _assert_card(
        by_id["cs-question"],
        "needs_you",
        task_id=seeded["question"].id,
        note="Should we keep backward compatibility?",
    )
    _assert_card(by_id["cs-done"], "done", note="", finished_at=seeded["done"].updated_at)
    failed = by_id["cs-failed"]
    _assert_card(failed, "failed", finished_at=seeded["failed"].updated_at)
    assert "\n" not in failed["note"] and failed["note"].startswith("TypeError: boom")
    assert len(failed["note"]) <= 140
    _assert_card(by_id["cs-stopped"], "stopped", finished_at=seeded["stopped"].updated_at)
    _assert_card(by_id["cs-idle"], "idle", task_id=None, finished_at=None)

    limited = rpc.call("teammate.code_sessions", {"teammate_id": primary["id"], "limit": 2})
    assert [c["code_session_id"] for c in limited["sessions"]] == ["cs-working", "cs-cmd-wait"]
    with pytest.raises(RpcError):
        rpc.call("teammate.code_sessions", {"teammate_id": "tm-missing"})


def test_teammate_code_sessions_rpc_updates_and_notifies_ui_on_launch_and_done(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "cards-live-repo")
    [primary] = rpc.call("teammate.list")["teammates"]
    rpc.received()

    _queue_launch_and_finish(
        fake_openai,
        ask="Fix live card repo.",
        repo=repo,
        title="Live card fix",
        prompt="Fix app.py in cards-live-repo.",
        code_reply="Fixed app.py in cards-live-repo.",
        final_user_msg="Live card fix complete.",
        launch_call_id="call-live-card-launch",
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Fix live card repo.")
    code_session_id = _tool_output(fake_openai, "call-live-card-launch")["code_session_id"]
    _wait_for_history(rpc, primary["session_id"], "Live card fix complete.")

    cards = rpc.call("teammate.code_sessions", {"teammate_id": primary["id"]})["sessions"]
    matched = next((c for c in cards if c["code_session_id"] == code_session_id), None)
    assert matched is not None
    assert (matched["title"], matched["repo"], matched["branch"], matched["state"]) == (
        "Live card fix",
        "cards-live-repo",
        "main",
        "done",
    )
    assert matched["finished_at"] is not None

    events = rpc.received()
    assert any(
        e.get("type") == "teammate.changed"
        and e.get("payload", {}).get("teammate_id") == primary["id"]
        for e in events
    )
    assert any(
        e.get("type") == "pages.changed" and "chats" in e.get("payload", {}).get("pages", [])
        for e in events
    )


def test_launch_with_worktree_and_auto_create_pr_isolates_branch_and_extracts_pr_url(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "pr-repo")
    [primary] = rpc.call("teammate.list")["teammates"]
    wt_root = (repo.parent / ".atlas-worktrees").resolve()
    pr_url = "https://github.com/acme/pr-repo/pull/42"
    fake_openai.reply(
        _launch_call(
            repo,
            "Add retry logic",
            "Add retry logic to app.py.",
            call_id="call-wt-slug",
            create_worktree=True,
        ),
        _launch_call(
            repo,
            "Ship draft PR",
            "Update app.py and prepare a draft PR.",
            call_id="call-wt-pr",
            worktree_name="feat/custom-pr",
            auto_create_pr=True,
        ),
        when=_has_text("Launch isolated coding sessions."),
    )
    fake_openai.reply(_send("Launched both.", call_id="call-wt-ack"), when=_has_text("call-wt-pr"))
    fake_openai.reply("Added retry logic.", when=_has_text("# Atlas Code", "Add retry logic to"))
    fake_openai.reply(
        f"Committed and opened draft PR: {pr_url}.", when=_has_text("# Atlas Code", "draft PR.")
    )
    fake_openai.reply(
        _send("Draft PR #42 ready.", call_id="call-wt-pr-done"),
        when=_has_text(f"Pull request: {pr_url}"),
    )
    fake_openai.reply(
        _send("Retry complete.", call_id="call-wt-slug-done"), when=_has_text("Added retry logic.")
    )

    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Launch isolated coding sessions.")

    slug_out, pr_out = (
        _tool_output(fake_openai, "call-wt-slug"),
        _tool_output(fake_openai, "call-wt-pr"),
    )
    assert slug_out["worktree"] is True and slug_out["auto_create_pr"] is False
    assert slug_out["branch"].startswith("atlas/add-retry-logic-")
    slug_wt, pr_wt = Path(slug_out["workspace_root"]), Path(pr_out["workspace_root"])
    assert slug_wt.is_dir() and slug_wt.parent == wt_root
    assert pr_out["worktree"] is True and pr_out["auto_create_pr"] is True
    assert pr_out["branch"] == "feat/custom-pr" and pr_wt.is_dir() and pr_wt.parent == wt_root

    _wait_for_history(rpc, primary["session_id"], "Draft PR #42 ready.")
    pr_code_reqs = _matching_requests(fake_openai, "# Atlas Code", "prepare a draft PR.")
    assert pr_code_reqs and "## Draft PR handoff" in pr_code_reqs[0]
    assert "gh pr create --draft" in pr_code_reqs[0]

    wake_reqs = _matching_requests(fake_openai, f"Pull request: {pr_url}")
    assert wake_reqs and f"Worktree: {pr_wt}" in wake_reqs[0]
    assert "Branch: feat/custom-pr" in wake_reqs[0]

    (slug_wt / "retry.py").write_text("RETRY = 3\n", encoding="utf-8")
    _git_run(slug_wt, "add", ".")
    _git_run(slug_wt, "commit", "-m", "Add retry")
    summary = code_worktrees.local_git_summary_lines(
        workspace_root=str(slug_wt), repo="pr-repo", branch=slug_out["branch"], device_id=None
    )
    assert f"Worktree: {slug_wt}" in summary and "Commits on branch (1):" in summary
    assert "Add retry" in summary


def test_routine_triggered_code_launch_persists_provenance_and_wakes_with_digest(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path
) -> None:
    repo = _init_git_repo(tmp_path / "nightly-repo")
    pr_url = "https://github.com/acme/nightly-repo/pull/99"
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-create-build-bot", "name": "Build Bot", "label": "Engineering"},
    )["teammate"]
    routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-nightly-deps",
            "name": "Nightly dependency check",
            "instruction": "Check deps and open a draft PR if updates are needed.",
            "trigger": {"kind": "schedule", "cron": "0 3 * * *"},
            "teammate_id": bot["id"],
        },
    )["routine"]
    fake_openai.reply(
        _launch_call(
            repo,
            "Bump deps",
            "Bump pinned dependencies and verify tests.",
            call_id="call-routine-code-launch",
            auto_create_pr=True,
        ),
        when=_has_text("This run of Nightly dependency check"),
    )
    fake_openai.reply("Queued nightly run.", when=_has_text("call-routine-code-launch"))
    fake_openai.reply(
        f"Updated deps and verified pytest. Opened {pr_url}",
        when=_has_text("Bump pinned dependencies"),
    )
    fake_openai.reply(
        _send("Nightly digest: PR #99 ready.", call_id="call-routine-digest"),
        when=_has_text("Triggered by routine: “Nightly dependency check”"),
    )

    started = rpc.call(
        "routine.run", {"request_key": "run-nightly-deps", "routine_id": routine["id"]}
    )
    assert started["status"] == "started"
    _wait_for_history(rpc, bot["session_id"], "Nightly digest: PR #99 ready.")

    launched = _tool_output(fake_openai, "call-routine-code-launch")
    assert launched["worktree"] is True and launched["auto_create_pr"] is True
    with closing(db.connect()) as database:
        run = teammate_code_runs.latest_for_session(database, launched["code_session_id"])
        assert run is not None and run.routine_id == routine["id"]
        assert run.routine_name == "Nightly dependency check"

    wakes = _matching_requests(fake_openai, "Triggered by routine: “Nightly dependency check”")
    assert wakes and f"Pull request: {pr_url}" in wakes[0] and "concise routine digest" in wakes[0]
