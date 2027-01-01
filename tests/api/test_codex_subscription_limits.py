"""Work on the user's ChatGPT subscription when their plan reaches its Codex usage limit
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import claude_subscription, claude_turns, model_tries, own_model
from atlas.harness.codex_turns import AT_ITS_LIMIT
from tests.api.rpc import Rpc, RpcError
from tests.api.task_statuses import task_of, until_status
from tests.fakes import fake_claude
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import Call, FakeCodex, Started, Step, reviewing
from tests.fakes.fake_model_providers import FakeProviders, Quota
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import quiet_for

type Json = dict[str, Any]

REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}
ROUTINE: Json = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}


def _said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _child(started: Started) -> bool:
    return "Your assignment:" in started.prompt


def _reported(started: Started) -> bool:
    return not _child(started) and REPORT in started.prompt


def test_a_routines_run_at_the_plans_limit_waits_for_the_reset_then_finishes_by_itself(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    resets = clock.now + timedelta(minutes=40)
    fake_codex.at_its_limit(resets.timestamp())
    fake_codex.turn(
        Step(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]

    waiting = until_status(rpc, task_id, "waiting", "failed", "completed")
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")
    assert len(fake_codex.runs) == 1
    health = rpc.call("model.health")
    assert health["kind"] == "plan_limit"
    assert health["fix"] == "yours"
    assert health["resets_at"] == resets.timestamp()
    assert health["problem"] == AT_ITS_LIMIT
    clock.now = resets - timedelta(minutes=1)
    assert quiet_for(1, lambda: len(fake_codex.runs) > 1)
    fake_codex.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    done = until_status(rpc, task_id, "completed", "failed")
    assert done["status"] == "completed"
    assert len(fake_codex.runs) == 2
    assert rpc.call("model.health")["problem"] is None
    [check] = rpc.call("routine.list")["routines"][0]["checks"]
    assert (check["task_id"], check["outcome"]) == (task_id, "quiet")


def test_a_subagent_at_the_plans_limit_waits_and_its_parent_hears_its_report_after_the_reset(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.turn(
        Step(Call("Task", RESEARCH, "call_task")),
        Step(_said("Researching Acme in the background.", "call_on_it")),
    )
    fake_codex.turn(Step(REPORT), when=_child)
    fake_codex.turn(Step(_said("Acme renews in March, per the research.")), when=_reported)
    resets = clock.now + timedelta(minutes=40)
    fake_codex.at_its_limit(resets.timestamp(), when=_child)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")

    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    helper = until_status(rpc, helper["id"], "waiting", "failed", "completed")
    assert (helper["status"], helper["wait_reason"]) == ("waiting", "plan-limit")
    parent = task_of(rpc, helper["parent_id"])
    assert (parent["status"], parent["wait_reason"]) == ("waiting", "children")
    fake_codex.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    events = rpc.events_until_complete(session_id=session)
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March, per the research."
    ]
    assert task_of(rpc, helper["id"])["status"] == "completed"
    assert task_of(rpc, helper["parent_id"])["status"] == "completed"


def test_a_chat_at_the_plans_limit_waits_for_the_reset_then_answers_by_itself(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(hours=2)
    fake_codex.at_its_limit(resets.timestamp())
    fake_codex.turn(Step(_said("Dana runs sales at Acme.")))
    session = rpc.call("session.create")["session_id"]

    assert rpc.submit(session, "Who is Dana at Acme?")[-1]["payload"]["status"] == "yielded"

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")
    waits = task["plan_limit"]
    assert (waits["plan"], waits["said"]) == ("ChatGPT", AT_ITS_LIMIT)
    assert waits["resets_at"] == resets.timestamp()
    assert resets.timestamp() <= waits["goes_on_at"] <= resets.timestamp() + 60
    fake_codex.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"
    [asked, answered] = rpc.call("session.history", {"session_id": session})["messages"]
    assert asked["text"] == "Who is Dana at Acme?"
    assert "Dana runs sales at Acme." in str(answered["parts"])


def test_leaving_the_plan_at_its_limit_clears_the_banner(
    rpc: Rpc, fake_codex: FakeCodex, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_line("model", "null")
    rpc.call("model_key.use_subscription", {"name": "chatgpt"})
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Dana runs sales at Acme.", "end_turn": True})
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana at Acme?")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")
    health = rpc.call("model.health")
    assert (health["kind"], health["fix"], health["problem"]) == (
        "plan_limit",
        "yours",
        AT_ITS_LIMIT,
    )
    assert health["resets_at"] is not None

    left = rpc.call("model_key.leave_subscription", {})

    assert left["use"] != "chatgpt-subscription"
    assert left["subscription"] is None
    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"
    assert len(fake_codex.runs) == 1
    assert rpc.call("model.health")["problem"] is None


def test_leaving_a_config_pinned_plan_at_its_limit_keeps_the_banner_and_wait(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana at Acme?")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")

    left = rpc.call("model_key.leave_subscription", {})

    assert left["use"] == "chatgpt-subscription"
    assert left["subscription"]["in_config"] is True
    assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT
    assert quiet_for(0.5, lambda: len(fake_codex.runs) > 1)
    still = task_of(rpc, task["id"])
    assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")
    assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT


def test_leaving_the_backup_while_primary_is_at_its_limit_keeps_the_banner_and_wait(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_line("model", "null")
    claude_bin = fake_claude.claude_program(tmp_path / "claude-bin")
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: claude_bin)
    claude = FakeClaude()
    claude.answer("ok")
    claude_turns.use_client(claude.connect)
    try:
        rpc.call("model_key.use_subscription", {"name": "chatgpt"})
        rpc.call("model_key.use_subscription", {"name": "claude", "role": "backup"})
        rpc.call("model_key.set_at_limit", {"at_limit": "wait"})
        fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
        session = rpc.call("session.create")["session_id"]

        rpc.submit(session, "Who is Dana at Acme?")

        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")

        left = rpc.call("model_key.leave_subscription", {"name": "claude"})

        assert left["subscription"]["name"] == "chatgpt"
        assert left["waterfall"]["backup"] is None
        assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT
        assert quiet_for(0.5, lambda: len(fake_codex.runs) > 1)
        still = task_of(rpc, task["id"])
        assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")
        assert len(fake_codex.runs) == 1
    finally:
        claude_turns.use_client(None)


def test_saving_a_companion_key_while_plan_is_at_its_limit_keeps_the_banner_and_wait(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_line("model", "null")
    rpc.call("model_key.use_subscription", {"name": "chatgpt"})
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana at Acme?")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")

    async def fake_check_key(_chosen: object, _key: object) -> str:
        return "works"

    async def fake_try_model(_chosen: object, _model: str, _key: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(own_model, "check_key", fake_check_key)
    monkeypatch.setattr(model_tries, "try_model", fake_try_model)

    saved = rpc.call(
        "model_key.save",
        {
            "provider": "openai",
            "model": "gpt-6-luna",
            "key": "sk-companion-key-12345678",
            "keep_subscription": True,
        },
    )

    assert saved["use"] == "chatgpt-subscription"
    assert saved["provider"] == "openai"
    assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT
    assert quiet_for(0.5, lambda: len(fake_codex.runs) > 1)
    still = task_of(rpc, task["id"])
    assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")
    assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT


def test_saving_a_companion_key_wakes_a_key_held_chat_while_plan_is_at_its_limit(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
) -> None:
    config.save_line("model", "null")
    rpc.call("model_key.use_subscription", {"name": "chatgpt"})
    old_key = "sk-ant-old-key-1234567890"
    new_key = "sk-ant-new-key-1234567890"
    providers = FakeProviders(keys={old_key, new_key})
    own_model.use_http(providers)
    try:
        rpc.call(
            "model_key.save",
            {
                "provider": "anthropic",
                "model": "claude-sonnet-5-5",
                "key": old_key,
                "keep_subscription": True,
            },
        )
        providers.keys.discard(old_key)
        key_session = rpc.call(
            "session.create", {"chat_mode": "direct", "model_override": "claude-sonnet-5-5"}
        )["session_id"]
        rpc.submit(key_session, "Answer on the saved key.")
        [task_key] = rpc.call("task.list", {"session_id": key_session})["tasks"]
        assert (task_key["status"], task_key["wait_reason"]) == ("waiting", "model")

        fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
        sub_session = rpc.call("session.create")["session_id"]
        rpc.submit(sub_session, "Who is Dana at Acme?")
        [task_sub] = rpc.call("task.list", {"session_id": sub_session})["tasks"]
        assert (task_sub["status"], task_sub["wait_reason"]) == ("waiting", "plan-limit")
        assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT

        providers.reply("Answered on the new Anthropic key.")
        rpc.call(
            "model_key.save",
            {
                "provider": "anthropic",
                "model": "claude-sonnet-5-5",
                "key": new_key,
                "keep_subscription": True,
            },
        )

        done_key = until_status(rpc, task_key["id"], "completed", "failed")
        assert done_key["status"] == "completed"
        assert quiet_for(0.5, lambda: len(fake_codex.runs) > 1)
        still_sub = task_of(rpc, task_sub["id"])
        assert (still_sub["status"], still_sub["wait_reason"]) == ("waiting", "plan-limit")
        assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT
    finally:
        own_model.use_http(None)


def test_saving_a_replacement_key_clears_provider_limit_during_paid_fallback(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
) -> None:
    config.save_line("model", "null")
    rpc.call("model_key.use_subscription", {"name": "chatgpt"})
    gemini_key = "AIza-fake-gemini-key-1234567890"
    claude_key = "sk-ant-working-key-1234567890"
    providers = FakeProviders(keys={gemini_key, claude_key})
    own_model.use_http(providers)
    try:
        rpc.call(
            "model_key.save",
            {
                "provider": "gemini",
                "model": "gemini-3.8-flash",
                "key": gemini_key,
                "keep_subscription": True,
            },
        )
        fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
        sub_session = rpc.call("session.create")["session_id"]
        rpc.submit(sub_session, "Wait on ChatGPT.")
        [task_sub] = rpc.call("task.list", {"session_id": sub_session})["tasks"]
        assert (task_sub["status"], task_sub["wait_reason"]) == ("waiting", "plan-limit")

        paid_session = rpc.call("session.create")["session_id"]
        rpc.submit(paid_session, "Use paid fallback.")
        [task_paid] = rpc.call("task.list", {"session_id": paid_session})["tasks"]
        assert (task_paid["status"], task_paid["wait_reason"]) == ("waiting", "plan-limit")

        providers.fail(Quota("day"))
        rpc.call(
            "model_key.approve_paid_fallback",
            {"request_key": "pay", "task_id": task_paid["id"]},
        )

        def on_gemini_limit() -> bool:
            health = rpc.call("model.health")
            current = task_of(rpc, task_paid["id"])
            return (
                current["status"] == "waiting"
                and current["wait_reason"] == "plan-limit"
                and current["plan_limit"]["plan"] == "your Gemini key"
                and health["kind"] == "plan_limit"
                and "Gemini" in (health["problem"] or "")
            )

        assert not quiet_for(5.0, on_gemini_limit)

        providers.reply("Answered on Anthropic.")
        saved = rpc.call(
            "model_key.save",
            {
                "provider": "anthropic",
                "model": "claude-sonnet-5-5",
                "key": claude_key,
                "keep_subscription": True,
            },
        )
        assert saved["waterfall"]["paid_fallback"]["provider"] == "anthropic"

        done_paid = until_status(rpc, task_paid["id"], "completed", "failed")
        assert done_paid["status"] == "completed"
        assert rpc.call("model.health")["problem"] is None
        still_sub = task_of(rpc, task_sub["id"])
        assert (still_sub["status"], still_sub["wait_reason"]) == ("waiting", "plan-limit")
        assert still_sub["plan_limit"]["plan"] == "ChatGPT"
    finally:
        own_model.use_http(None)


def test_saving_a_key_while_plan_is_config_pinned_keeps_the_banner_and_wait(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana at Acme?")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")

    async def fake_check_key(_chosen: object, _key: object) -> str:
        return "works"

    async def fake_try_model(_chosen: object, _model: str, _key: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(own_model, "check_key", fake_check_key)
    monkeypatch.setattr(model_tries, "try_model", fake_try_model)

    saved = rpc.call(
        "model_key.save",
        {
            "provider": "openai",
            "model": "gpt-6-luna",
            "key": "sk-pinned-key-12345678",
            "keep_subscription": False,
        },
    )

    assert saved["use"] == "chatgpt-subscription"
    assert saved["subscription"]["in_config"] is True
    assert saved["provider"] == "openai"
    assert rpc.call("model.health")["problem"] == AT_ITS_LIMIT
    assert quiet_for(0.5, lambda: len(fake_codex.runs) > 1)
    still = task_of(rpc, task["id"])
    assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")


def test_swapping_subscriptions_refuses_while_config_pinned(
    rpc: Rpc,
    fake_codex: FakeCodex,
) -> None:
    with pytest.raises(RpcError) as caught:
        rpc.call("model_key.swap_subscriptions", {})
    assert caught.value.code == RpcErrorCode.INVALID_PARAMS
    assert "config.yaml" in str(caught.value)


def test_swapping_subscriptions_while_both_are_limited_keeps_the_banner_and_wait(
    rpc: Rpc,
    fake_codex: FakeCodex,
    clock: MovableClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_line("model", "null")
    claude_bin = fake_claude.claude_program(tmp_path / "claude-bin")
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: claude_bin)
    claude = FakeClaude()
    claude.answer("ok")
    claude_turns.use_client(claude.connect)
    try:
        rpc.call("model_key.use_subscription", {"name": "chatgpt"})
        rpc.call("model_key.use_subscription", {"name": "claude", "role": "backup"})
        resets = (clock.now + timedelta(hours=2)).timestamp()
        fake_codex.at_its_limit(resets)
        claude.at_its_limit(resets)
        session = rpc.call("session.create")["session_id"]

        rpc.submit(session, "Who is Dana at Acme?")

        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")
        assert rpc.call("model.health")["kind"] == "plan_limit"
        codex_before = len(fake_codex.runs)
        claude_before = len(claude.sessions)

        swapped = rpc.call("model_key.swap_subscriptions", {})

        assert swapped["subscription"]["name"] == "claude"
        assert swapped["waterfall"]["backup"]["name"] == "chatgpt"
        assert rpc.call("model.health")["kind"] == "plan_limit"
        assert quiet_for(
            0.5,
            lambda: len(fake_codex.runs) > codex_before or len(claude.sessions) > claude_before,
        )
        still = task_of(rpc, task["id"])
        assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")
    finally:
        claude_turns.use_client(None)


def test_auto_review_at_the_plans_limit_fails_safe_without_running(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp(), when=reviewing)
    fake_codex.turn(
        Step(Call("UpdateRoutine", ROUTINE, "call_first")),
        Step(_said("Auto review could not run, so nothing was scheduled.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    assert [e for e in events if e["type"] == "approval.request"] == []
    assert rpc.call("routine.list")["routines"] == []
    assert any(reviewing(call) for call in fake_codex.calls)
