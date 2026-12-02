"""A Comeback across an engine restart runs once: a check that came due while the engine was off
starts one Comeback at the first pass after, and one admitted before the engine stopped, not yet
picked up, is picked up by the next engine and runs once
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta

from atlas import config, paths
from atlas.api.app import create_app
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    says,
    turn_of,
    wait_until,
)
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_when_a_comeback_starts import asks
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.holds import Hold
from tests.waits import quiet_for

ELSEWHERE = "Draft the Q3 plan."


@contextmanager
def engine(fake: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    app = create_app(openai=fake.client(), clock=clock, run_briefs=False, restart_within=0)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def _comebacks(fake: FakeOpenAI) -> int:
    return len([body for body in fake.requests if is_comeback(body)])


def test_a_check_due_while_the_engine_was_off_comes_back_once(fake_openai: FakeOpenAI) -> None:
    clock = MovableClock(at(8))
    config.save_rep_timezone("UTC")
    with engine(fake_openai, clock) as rpc:
        session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    with engine(fake_openai, clock) as rpc:
        wait_until(lambda: ended(item))
        assert quiet_for(0.75, lambda: len(check_rows(item)) > 1 or _comebacks(fake_openai) > 1)
        turn = turn_of(item)
        assert turn is not None and turn.session_id == session
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]


def test_a_comeback_admitted_before_a_restart_runs_once_after_it(fake_openai: FakeOpenAI) -> None:
    clock = MovableClock(at(8))
    config.save_rep_timezone("UTC")
    taken = Hold()
    with engine(fake_openai, clock) as rpc:
        _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
        settings = paths.config_file().read_text()
        clock.now = at(9) - timedelta(seconds=20)
        paths.config_file().write_text(settings + "execution:\n  active_tasks: 1\n")
        fake_openai.reply(taken, says("Here's the Q3 plan."), when=asks(ELSEWHERE))
        elsewhere = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": elsewhere, "text": ELSEWHERE})
        taken.wait_reached()
        clock.now = at(9)
        wait_until(lambda: turn_of(item) is not None)
        assert quiet_for(0.75, lambda: _comebacks(fake_openai) > 0)
    paths.config_file().write_text(settings)
    fake_openai.reply("", when=is_comeback)
    fake_openai.fallback_reply(says("Here's the Q3 plan."), when=asks(ELSEWHERE))

    with engine(fake_openai, clock):
        wait_until(lambda: ended(item))
        assert quiet_for(0.75, lambda: _comebacks(fake_openai) > 1)
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]
    assert _comebacks(fake_openai) == 1
