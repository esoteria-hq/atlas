"""A Comeback runs beside the check quarter (`next_checks.room`, a quarter of the places for work
at once): Wake-up checks filling it don't hold a Comeback back, and a Comeback takes none of its
places, so a Wake-up check waiting for room still waits for a Wake-up to end
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md, spec G6)."""

import pytest

from atlas import config
from tests.api.comeback_chats import at, chat_with_item, ended, is_comeback, wait_until
from tests.api.rpc import Rpc
from tests.api.test_a_due_next_check_starts_a_wake_up import check_rows, is_check, tracked
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import quiet_for

ACCOUNTS = ("acme", "globex", "initech")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _started(items: dict[str, str]) -> list[str]:
    return [name for name, item in items.items() if check_rows(item)]


def test_a_comeback_runs_while_wake_up_checks_fill_their_quarter(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """Eight places for work at once (the default) make a quarter of two."""
    config.save_rep_timezone("UTC")
    items = {name: tracked(fake_openai, rpc, name, at(9).timestamp()) for name in ACCOUNTS}
    _, hotel = chat_with_item(fake_openai, rpc, at(9).timestamp())
    first, second = Hold(), Hold()
    fake_openai.reply(first, "Nothing changed.", when=is_check)
    fake_openai.reply(second, "Nothing changed.", when=is_check)
    fake_openai.reply("Nothing changed.", when=is_check)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    first.wait_reached()
    second.wait_reached()
    try:
        wait_until(lambda: ended(hotel))
        assert len(_started(items)) == 2
        assert quiet_for(0.75, lambda: len(_started(items)) > 2)
    finally:
        first.release()
        second.release()

    wait_until(lambda: len(_started(items)) == 3)
