"""What wakes a chat waiting on a plan's limit, and what leaves it be: the choice the user made for
it holds until the reset, and one chat's choice isn't another's."""

import base64
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from atlas.harness import own_model
from atlas.harness.claude_turns import AT_ITS_LIMIT
from atlas.store import model_keys, plan_limit_waits, task_states, tasks
from atlas.store import subscription_waterfall as waterfall
from atlas.store.db import connect, transaction
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import Message, add_message
from tests.api.loop_passes import engine_passes
from tests.api.rpc import Rpc
from tests.api.task_statuses import task_of, until_status
from tests.api.test_page_asks import dan
from tests.api.test_what_happens_at_a_plan_limit import asked, choose, plans, task_in
from tests.api.test_ws_model_key import CLAUDE_KEY, FakeProviders
from tests.fakes import fake_claude, fake_codex
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import Call, FakeCodex, Started
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

__all__ = ["plans"]

type Json = dict[str, Any]
type Plans = tuple[FakeClaude, FakeCodex]

RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}


@pytest.fixture
def paid_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeProviders]:
    """The user's own Anthropic key, saved behind their plans."""
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    providers = FakeProviders(keys={CLAUDE_KEY}, fallback=("From the paid key.",))
    own_model.use_http(providers)
    with closing(connect()) as database:
        key = SecretStr(CLAUDE_KEY)
        model_keys.save(
            database, "anthropic", "claude-sonnet-5-5", key, now=3.0, keep_subscription=True
        )
    yield providers
    own_model.use_http(None)


def _wait_for_it(rpc: Rpc, session: str) -> None:
    said = {"request_key": f"wait-{session}", "task_id": task_in(rpc, session)["id"]}
    assert rpc.call("task.go_on_at_reset", said) == {"accepted": True}


def _limited(claude: FakeClaude, clock: MovableClock, hours: float = 2) -> float:
    resets = (clock.now + timedelta(hours=hours)).timestamp()
    claude.at_its_limit(resets)
    return resets


def test_a_plan_back_later_than_it_said_is_still_waited_for(
    rpc: Rpc, plans: Plans, clock: MovableClock, fake_openai: FakeOpenAI
) -> None:
    claude, _ = plans
    choose(rpc, "ask")
    resets = clock.now + timedelta(hours=2)
    claude.at_its_limit(resets.timestamp())
    _, session = asked(rpc)
    _wait_for_it(rpc, session)
    later = resets + timedelta(minutes=1)
    claude.at_its_limit(later.timestamp())

    clock.now = resets + timedelta(seconds=1)
    engine_passes(fake_openai)

    until(lambda: len(claude.sessions) == 2)
    waits = until_status(rpc, task_in(rpc, session)["id"], "waiting")["plan_limit"]
    assert waits["goes_on_at"] == later.timestamp()


def test_a_change_of_effort_alone_leaves_the_wait_as_it_is(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    claude, _ = plans
    choose(rpc, "ask")
    resets = _limited(claude, clock)
    _, session = asked(rpc)
    _wait_for_it(rpc, session)

    effort = {"model_override": None, "effort_override": "low"}
    rpc.call("session.set_model", {"request_key": "effort", "session_id": session, **effort})

    task = task_in(rpc, session)
    assert (task["status"], task["plan_limit"]["goes_on_at"]) == ("waiting", resets)
    assert len(claude.sessions) == 1


@pytest.mark.parametrize("choice", ["wait", "switch"])
def test_a_new_choice_reaches_the_chats_that_wait_already(
    rpc: Rpc, plans: Plans, clock: MovableClock, choice: str
) -> None:
    claude, codex = plans
    choose(rpc, "ask")
    resets = _limited(claude, clock)
    _, session = asked(rpc)
    codex.turn(fake_codex.Step("ChatGPT answers."))

    choose(rpc, choice)

    if choice == "wait":
        assert task_in(rpc, session)["plan_limit"]["goes_on_at"] == resets
        assert codex.runs == []
    else:
        done = until_status(rpc, task_in(rpc, session)["id"], "completed", "failed")
        assert done["status"] == "completed" and len(codex.runs) == 1


def test_the_paid_key_answers_only_the_chat_it_was_pressed_in(
    rpc: Rpc, plans: Plans, clock: MovableClock, paid_key: FakeProviders
) -> None:
    claude, _ = plans
    choose(rpc, "ask")
    resets = _limited(claude, clock)
    _, waits = asked(rpc, "Chat A")
    _, pays = asked(rpc, "Chat B")
    _wait_for_it(rpc, waits)
    pressed = task_in(rpc, pays)["id"]

    rpc.call("model_key.approve_paid_fallback", {"request_key": "pay", "task_id": pressed})

    assert until_status(rpc, pressed, "completed", "failed")["status"] == "completed"
    left = task_in(rpc, waits)
    assert (left["status"], left["plan_limit"]["goes_on_at"]) == ("waiting", resets)


def test_trying_one_plan_again_leaves_the_approved_key_in_use(
    rpc: Rpc, plans: Plans, clock: MovableClock, paid_key: FakeProviders
) -> None:
    claude, codex = plans
    choose(rpc, "ask")
    _limited(claude, clock)
    _, first = asked(rpc)
    pressed = task_in(rpc, first)["id"]
    rpc.call("model_key.approve_paid_fallback", {"request_key": "pay", "task_id": pressed})
    until_status(rpc, pressed, "completed", "failed")
    codex.at_its_limit((clock.now + timedelta(hours=3)).timestamp())
    on_chatgpt = {"chat_mode": "direct", "model_override": "gpt-5.4"}
    pinned = rpc.call("session.create", on_chatgpt)["session_id"]
    rpc.submit(pinned, "Pinned")

    rpc.call("task.continue", {"request_key": "again", "task_id": task_in(rpc, pinned)["id"]})

    assert asked(rpc, "Another chat")[0] == "complete"


@pytest.mark.parametrize("on", ["claude", "chatgpt"])
def test_trying_a_plan_again_asks_the_plan_though_a_key_is_approved(
    rpc: Rpc, plans: Plans, clock: MovableClock, paid_key: FakeProviders, on: str
) -> None:
    """Its user raised the limit, and pressed for the plan and not for what costs them."""
    claude, codex = plans
    choose(rpc, "ask")
    _limited(claude, clock)
    codex.at_its_limit((clock.now + timedelta(hours=3)).timestamp())
    model = {"model_override": "gpt-5.4"} if on == "chatgpt" else {}
    waits = rpc.call("session.create", {"chat_mode": "direct", **model})["session_id"]
    rpc.submit(waits, "Chat A")
    _, pays = asked(rpc, "Chat B")
    pressed = task_in(rpc, pays)["id"]
    rpc.call("model_key.approve_paid_fallback", {"request_key": "pay", "task_id": pressed})
    until_status(rpc, pressed, "completed", "failed")
    paid = len(paid_key.requests)
    claude.plan_resets()
    codex.plan_resets()
    claude.turn(fake_claude.Step("Dana runs sales."))
    codex.turn(fake_codex.Step("Dana runs sales."))

    rpc.call("task.continue", {"request_key": "again", "task_id": task_in(rpc, waits)["id"]})

    done = until_status(rpc, task_in(rpc, waits)["id"], "completed", "failed")
    assert done["status"] == "completed"
    asked_with_tools = [body for _, body in paid_key.requests[paid:] if "tools" in body]
    assert asked_with_tools == []


def test_a_chat_the_user_moved_takes_its_helpers_along(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    """Told never to switch by itself, Atlas still doesn't leave a helper on the plan the user took
    the chat off."""
    claude, codex = plans
    choose(rpc, "ask")
    _limited(claude, clock, hours=72)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate the Acme research")

    def helper(started: Started) -> bool:
        return "Your assignment:" in started.prompt

    said = {"content": "On it.", "end_turn": True}
    codex.turn(
        fake_codex.Step(Call("Task", RESEARCH, "call_task")),
        fake_codex.Step(Call("SendToUser", said, "call_send")),
    )
    codex.turn(fake_codex.Step("Acme renews in March."), when=helper)

    moved = {"request_key": "m", "session_id": session, "model_override": "gpt-5.4"}
    rpc.call("session.set_model", moved)

    def helpers() -> list[Json]:
        return [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]

    until(lambda: bool(helpers()))
    done = until_status(rpc, helpers()[0]["id"], "waiting", "completed", "failed")
    assert done["status"] == "completed"
    assert len(claude.sessions) == 1


def test_a_question_on_a_page_ends_saying_so_as_it_shows_no_card(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    claude, _ = plans
    choose(rpc, "ask")
    _limited(claude, clock)

    accepted = rpc.call("page.ask", {"page": dan(), "text": "Who is Dan?"})

    done = until_status(rpc, accepted["task_id"], "waiting", "failed", "completed")
    assert (done["status"], done["result"]) == ("failed", AT_ITS_LIMIT)


def test_only_a_chat_nothing_else_will_wake_needs_the_user(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    claude, _ = plans
    choose(rpc, "ask")
    _limited(claude, clock)
    _, session = asked(rpc)
    assert rpc.call("session.marks", {})["marks"] == {session: "needs_you"}

    _wait_for_it(rpc, session)

    assert rpc.call("session.marks", {})["marks"] == {session: "working"}


def test_a_reset_the_plan_never_gave_is_not_made_up(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    choose(rpc, "wait")
    with closing(connect()) as database:
        now = clock.now.timestamp()
        waterfall.record_cooldown(database, "claude", now=now, resets_at=None, reason="rate_limit")

    _, session = asked(rpc)

    assert task_in(rpc, session)["plan_limit"]["resets_at"] is None


def test_another_model_of_the_same_program_sends_a_coding_turn_on(
    rpc: Rpc, clock: MovableClock, tmp_path: Path
) -> None:
    """A limit may be one model's alone."""
    bound = {"workspace_root": str(tmp_path), "harness": "claude_code"}
    session = rpc.call("code_session.create", bound)["session"]["session_id"]
    with closing(connect()) as database:
        now = clock.now.timestamp()
        message = add_message(database, session, Message("user", "Fix it"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Fix it",
            trigger="chat",
            toolset="code",
            owner="runner",
            now=now,
        )
        met = PlanLimit("Claude Code", "You've hit your Opus limit", None)
        assert plan_limit_waits.wait(database, task, met, now=now, goes_on="once_told")
        with transaction(database):
            task_states.yield_to_waiting(database, task.id, task.owner, task.epoch)
    assert task_of(rpc, task.id)["wait_reason"] == "plan-limit"

    model = {"request_key": "m", "session_id": session, "model_override": "sonnet"}
    rpc.call("code_session.update", model)

    until(lambda: task_of(rpc, task.id)["wait_reason"] != "plan-limit")


def test_an_answer_asked_for_again_leaves_the_right_note(
    rpc: Rpc, plans: Plans, clock: MovableClock
) -> None:
    claude, codex = plans
    claude.turn(fake_claude.Step("Dana runs sales."))
    claude.turn(fake_claude.Step("Claude says March."))
    codex.turn(fake_codex.Step("Since March."))
    codex.turn(fake_codex.Step("Since March, again."))
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    rpc.submit(session, "Who is Dana?")

    def on(model: str | None, key: str) -> None:
        chosen = {"request_key": key, "session_id": session, "model_override": model}
        rpc.call("session.set_model", chosen)

    def ask_again() -> None:
        messages = rpc.call("session.history", {"session_id": session})["messages"]
        last = [each for each in messages if each["role"] == "rep"][-1]["id"]
        again = {"truncate_before_message_id": last, "confirm_truncate": True}
        rpc.call("prompt.submit", {"session_id": session, "text": "Since when?", **again})
        rpc.events_until_complete(session_id=session)

    def noted() -> list[list[str]]:
        messages = rpc.call("session.history", {"session_id": session})["messages"]
        replies = [each for each in messages if each["role"] == "atlas"]
        return [[change["ai"] for change in each.get("ai_changes", [])] for each in replies]

    on("gpt-5.4", "to-chatgpt")
    rpc.submit(session, "Since when?")
    assert noted() == [[], ["ChatGPT"]]
    ask_again()
    assert noted() == [[], ["ChatGPT"]]
    on(None, "back")
    ask_again()
    assert noted() == [[], []]
