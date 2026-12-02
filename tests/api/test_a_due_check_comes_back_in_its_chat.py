"""When the Next check of an Open item the user's chat opened comes due and that chat is quiet,
Atlas takes a turn of its own in that chat, a Comeback, instead of a Wake-up whose card lands on
Needs you; while the chat's turn is unfinished, or proactivity is off, the check waits and writes
nothing; a chat deleted meanwhile falls back to the Wake-up
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
from contextlib import closing

import pytest

from atlas import config, paths
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    item_now,
    says,
    turn_of,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.holds import Hold
from tests.waits import quiet_for


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def check_cards(item: str) -> list[str]:
    with closing(connect()) as database:
        return [
            str(task_id)
            for (task_id,) in database.execute(
                "SELECT task_id FROM execution_cards WHERE origin_kind='check' AND open_item_id=?",
                (item,),
            )
        ]


def test_a_due_check_on_a_quiet_chats_item_is_a_turn_of_atlas_s_own_in_that_chat(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    chats = len(rpc.call("session.list")["sessions"])
    fake_openai.reply(
        says("The Harbour dropped to €180 a night. Want me to book it?"), when=is_comeback
    )

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    turn = turn_of(item)
    assert turn is not None
    assert (turn.session_id, turn.trigger, turn.toolset) == (session, "chat", "chat")
    assert turn.status == "completed"
    [request] = [body for body in fake_openai.requests if is_comeback(body)]
    assert f"Open item {item} from this chat has come due" in json.dumps(conversation(request))
    assert check_cards(item) == []
    assert [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item] == []
    assert len(rpc.call("session.list")["sessions"]) == chats
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["role"] for m in shown].count("rep") == 1
    assert (shown[-1]["role"], shown[-1]["text"]) == (
        "atlas",
        "The Harbour dropped to €180 a night. Want me to book it?",
    )
    assert quiet_for(0.75, lambda: len(check_rows(item)) > 1)
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]


def test_a_due_check_waits_while_its_chats_turn_is_running_then_comes_back(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    stall = Hold()
    fake_openai.reply(stall, says("The Alfama has a rooftop bar."))
    rpc.send("prompt.submit", {"session_id": session, "text": "Does the Alfama have a bar?"})
    stall.wait_reached()

    clock.now = at(9, 5)
    assert quiet_for(0.75, lambda: check_rows(item))
    fake_openai.reply(says("The Harbour is still €210."), when=is_comeback)
    stall.release()

    wait_until(lambda: ended(item))
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]
    turn = turn_of(item)
    assert turn is not None and turn.session_id == session


def test_while_proactivity_is_off_nothing_comes_back_and_once_it_is_on_it_does(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(settings + "proactivity:\n  enabled: false\n")
    fake_openai.reply(says("The Harbour is still €210."), when=is_comeback)

    clock.now = at(9, 5)
    assert quiet_for(0.75, lambda: check_rows(item))
    assert item_now(item).check_at == at(9).timestamp()
    with closing(connect()) as database:
        latest = tasks.latest_top_level(database, session)
    assert latest is not None and latest.status == "completed"

    paths.config_file().write_text(settings)
    wait_until(lambda: ended(item))
    turn = turn_of(item)
    assert turn is not None and turn.session_id == session


def test_a_chat_deleted_before_its_check_falls_back_to_a_wake_up(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    rpc.call("session.delete", {"session_id": session})
    fake_openai.reply(
        "Nothing changed.", when=lambda body: "This run follows up Open item" in str(body)
    )

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)))

    turn = turn_of(item)
    assert turn is not None and (turn.trigger, turn.toolset) == ("event", "wake_up")
