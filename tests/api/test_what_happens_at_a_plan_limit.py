"""The user's choice of what Atlas does when the plan its work runs on is used up (`at_limit`), and
what they can press while a chat waits one out."""

from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.harness import (
    claude_subscription,
    claude_turns,
    codex_app_server,
    codex_subscription,
    codex_turns,
)
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall
from atlas.store.db import connect
from tests.api.loop_passes import engine_passes
from tests.api.rpc import Rpc
from tests.api.task_statuses import until_status
from tests.fakes import fake_claude, fake_codex
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import FakeCodex
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def plans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[tuple[FakeClaude, FakeCodex]]:
    """Chats run on Claude, with ChatGPT connected behind it."""
    claude_bin = fake_claude.claude_program(tmp_path)
    codex_bin = fake_codex.codex_program(tmp_path)
    monkeypatch.setattr(claude_subscription, "users_claude", lambda: claude_bin)
    monkeypatch.setattr(codex_subscription, "users_codex", lambda: codex_bin)
    claude, codex = FakeClaude(), FakeCodex()
    claude_turns.use_client(claude.connect)
    codex_app_server.use_server(codex.start)
    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", now=1.0)
        waterfall.save_backup(database, waterfall.SubscriptionSpec("chatgpt"), now=2.0)
    yield claude, codex
    claude_turns.use_client(None)
    codex_app_server.use_server(None)


def choose(rpc: Rpc, choice: str) -> None:
    shown = rpc.call("model_key.set_at_limit", {"request_key": choice, "at_limit": choice})
    assert shown["waterfall"]["at_limit"] == choice


def asked(rpc: Rpc, words: str = "Who is Dana?") -> tuple[str, str]:
    """A direct chat's first message: how its run ended, and the chat."""
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    return rpc.submit(session, words)[-1]["payload"]["status"], session


def task_in(rpc: Rpc, session: str) -> Json:
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    return task


def test_by_default_another_plan_answers(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    claude, codex = plans
    claude.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    codex.turn(fake_codex.Step("ChatGPT answers."))

    assert rpc.call("model_key.get")["waterfall"]["at_limit"] == "switch"
    assert asked(rpc)[0] == "complete"


def test_the_chat_keeps_where_another_plan_took_over_and_why(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    claude, codex = plans
    claude.turn(fake_claude.Step("Dana runs sales."))
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    rpc.submit(session, "Who is Dana?")
    resets = (clock.now + timedelta(hours=2)).timestamp()
    claude.at_its_limit(resets)
    codex.turn(fake_codex.Step("Since March."))
    codex.turn(fake_codex.Step("In Berlin."))

    second, third = rpc.submit(session, "Since when?"), rpc.submit(session, "Where?")

    change = {"ai": "ChatGPT", "before": "Claude", "at_its_limit": True, "until": resets}
    assert [e["payload"] for e in second if e["type"] == "ai.changed"] == [change]
    assert not [e for e in third if e["type"] == "ai.changed"]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    replies = [message for message in history if message["role"] == "atlas"]
    # Beside the parts: a desktop of an earlier release draws every part it is given.
    assert [[part["kind"] for part in each["parts"]] for each in replies] == [["text"]] * 3
    assert [each.get("ai_changes", []) for each in replies] == [[], [{"at": 0, **change}], []]


def test_with_every_plan_used_up_the_chat_waits_for_the_first_to_reset(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    claude, codex = plans
    first = clock.now + timedelta(hours=1)
    claude.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    codex.at_its_limit(first.timestamp())
    status, session = asked(rpc)

    waits = task_in(rpc, session)["plan_limit"]
    assert status == "yielded"
    assert (waits["plan"], waits["resets_at"]) == ("ChatGPT", first.timestamp())
    assert waits["goes_on_at"] == first.timestamp()


@pytest.mark.parametrize("last_says_when", [True, False])
def test_the_wait_is_for_the_first_plan_back_whichever_was_tried_last(
    rpc: Rpc,
    plans: tuple[FakeClaude, FakeCodex],
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    last_says_when: bool,
) -> None:
    """The last one tried resets days later, or never said when."""

    def never(_: Json) -> None:
        return None

    if not last_says_when:
        monkeypatch.setattr(codex_turns, "resets_at", never)
    claude, codex = plans
    first = clock.now + timedelta(minutes=5)
    claude.at_its_limit(first.timestamp())
    codex.at_its_limit((clock.now + timedelta(days=3)).timestamp())
    _, session = asked(rpc)

    waits = task_in(rpc, session)["plan_limit"]

    assert (waits["plan"], waits["goes_on_at"]) == ("Claude", first.timestamp())
    claude.plan_resets()
    claude.turn(fake_claude.Step("Dana runs sales."))
    clock.now = first + timedelta(seconds=5)
    done = until_status(rpc, task_in(rpc, session)["id"], "completed", "failed")
    assert done["status"] == "completed"


def test_a_plan_that_never_said_when_is_tried_again_before_one_days_away(
    rpc: Rpc,
    plans: tuple[FakeClaude, FakeCodex],
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(_: Json) -> None:
        return None

    monkeypatch.setattr(codex_turns, "resets_at", never)
    claude, codex = plans
    days = (clock.now + timedelta(days=3)).timestamp()
    claude.at_its_limit(days)
    codex.at_its_limit(days)
    _, session = asked(rpc)
    task = task_in(rpc, session)
    waits = task["plan_limit"]
    assert (waits["plan"], waits["resets_at"]) == ("Claude", days)
    assert waits["goes_on_at"] <= (clock.now + timedelta(minutes=30)).timestamp()
    codex.plan_resets()
    codex.turn(fake_codex.Step("Dana runs sales."))

    clock.now += timedelta(minutes=31)

    done = until_status(rpc, task["id"], "completed", "failed")
    assert done["status"] == "completed" and len(claude.sessions) == 1


def test_told_to_wait_atlas_sends_nothing_to_the_other_plan(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    claude, codex = plans
    choose(rpc, "wait")
    resets = (clock.now + timedelta(hours=2)).timestamp()
    claude.at_its_limit(resets)

    status, session = asked(rpc)

    assert status == "yielded" and codex.runs == [] and codex.calls == []
    assert task_in(rpc, session)["plan_limit"]["goes_on_at"] >= resets
    assert rpc.call("model_key.get")["waterfall"]["active_fallback"] is None


def test_told_to_ask_the_chat_waits_until_the_user_says_to_wait(
    rpc: Rpc,
    plans: tuple[FakeClaude, FakeCodex],
    clock: MovableClock,
    fake_openai: FakeOpenAI,
) -> None:
    claude, codex = plans
    choose(rpc, "ask")
    resets = clock.now + timedelta(hours=2)
    claude.at_its_limit(resets.timestamp())
    status, session = asked(rpc)
    task = task_in(rpc, session)
    assert status == "yielded" and codex.runs == []
    assert (task["plan_limit"]["resets_at"], task["plan_limit"]["goes_on_at"]) == (
        resets.timestamp(),
        None,
    )

    said = rpc.call("task.go_on_at_reset", {"request_key": "wait", "task_id": task["id"]})

    assert said == {"accepted": True}
    assert task_in(rpc, session)["plan_limit"]["goes_on_at"] == resets.timestamp()
    claude.plan_resets()
    claude.turn(fake_claude.Step("Dana runs sales."))
    clock.now = resets + timedelta(minutes=2)
    engine_passes(fake_openai)
    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"


def test_given_another_plans_model_a_waiting_chat_goes_on_at_once(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    claude, codex = plans
    choose(rpc, "ask")
    claude.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    _, session = asked(rpc)
    task = task_in(rpc, session)
    codex.turn(fake_codex.Step("ChatGPT carries on."))

    rpc.call(
        "session.set_model",
        {"request_key": "m", "session_id": session, "model_override": "gpt-5.4"},
    )

    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"
    assert "Who is Dana?" in str(codex.runs[-1].prompts)


def test_try_again_asks_the_plan_whatever_it_said_last(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock
) -> None:
    """A user who raised their limit doesn't wait for a reset that no longer matters."""
    claude, _ = plans
    choose(rpc, "ask")
    claude.at_its_limit((clock.now + timedelta(days=3)).timestamp())
    _, session = asked(rpc)
    task = task_in(rpc, session)
    claude.plan_resets()
    claude.turn(fake_claude.Step("Dana runs sales."))

    rpc.call("task.continue", {"request_key": "again", "task_id": task["id"]})

    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"


def test_stopping_a_waiting_chat_ends_the_wait(
    rpc: Rpc, plans: tuple[FakeClaude, FakeCodex], clock: MovableClock, fake_openai: FakeOpenAI
) -> None:
    claude, _ = plans
    choose(rpc, "wait")
    resets = clock.now + timedelta(hours=2)
    claude.at_its_limit(resets.timestamp())
    _, session = asked(rpc)
    task = task_in(rpc, session)

    rpc.call("task.stop", {"request_key": "stop", "task_id": task["id"]})
    claude.plan_resets()
    clock.now = resets + timedelta(minutes=2)
    engine_passes(fake_openai)

    stopped = task_in(rpc, session)
    assert (stopped["status"], stopped.get("plan_limit")) == ("stopped", None)
    assert len(claude.sessions) == 1


@pytest.mark.parametrize("written", ["later", "[]", "''"])
def test_a_choice_atlas_does_not_know_is_the_default(rpc: Rpc, written: str) -> None:
    config.save_line("at_plan_limit", written)
    assert rpc.call("model_key.get")["waterfall"]["at_limit"] == "switch"
