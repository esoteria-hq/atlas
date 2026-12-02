"""A chat deleted while its Comeback works hands the item's check back even when the engine stops
between stopping the Comeback and handing the check back: the next engine hands it back, so the
check is not left due with its row taken by a stopped turn (formal/wake_ups: NoCheckLeftBehind;
docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from collections.abc import Generator
from contextlib import closing, contextmanager

from atlas import config
from atlas.api.app import create_app
from atlas.store import comebacks, tasks
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    is_comeback,
    turn_of,
    wait_until,
)
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.holds import Hold


@contextmanager
def engine(fake: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    app = create_app(openai=fake.client(), clock=clock, run_briefs=False, restart_within=0)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def _forget_session_until_its_first_await(session: str, comeback: str, now: float) -> None:
    """What `task_cleanup.forget_session` has written when it first awaits: the chat's Comeback
    rows named (`comebacks.leaving`) and its Comeback stopped (`delete_task`'s `tasks.stop`)."""
    with closing(connect()) as database:
        comebacks.leaving(database, session)
        tasks.stop(database, comeback, now=now, cancel_routines=False)


def test_a_check_a_deleted_chats_comeback_took_comes_back_after_a_restart(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(at(8))
    config.save_rep_timezone("UTC")
    working = Hold()
    with engine(fake_openai, clock) as rpc:
        session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
        fake_openai.reply(working, "", when=is_comeback)
        clock.now = at(9, 5)
        working.wait_reached()
        comeback = turn_of(item)
        assert comeback is not None
        _forget_session_until_its_first_await(session, comeback.id, clock().timestamp())
    # The engine stopped there, its run cut off: the rest of forget_session, its hand-back
    # among it, never ran.
    fake_openai.fallback_reply("", when=is_comeback)

    clock.now = at(9, 10)
    with engine(fake_openai, clock):
        wait_until(lambda: len(check_rows(item)) == 2)
    assert check_rows(item)[0][1] == comeback.id
