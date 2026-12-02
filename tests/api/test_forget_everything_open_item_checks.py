"""Forget everything leaves none of an Open item's words behind, in its Next check or in a check
that already finished."""

from contextlib import closing
from datetime import timedelta

from atlas.store.db import connect
from tests.api.model_calls import wait_progressing
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.api.test_rounds_close_the_day import CHECK, tracked
from tests.api.test_rounds_close_the_day import app_options as app_options
from tests.api.test_rounds_close_the_day import clock as clock
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NAME = "Zanzibar Quillworks"


def test_forget_everything_keeps_none_of_an_items_words_in_its_finished_check_run(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    tracked(fake_openai, rpc, session, NAME, clock)
    before = len(fake_openai.requests)
    fake_openai.reply("Nothing has changed; stay quiet.", when=lambda r: CHECK in str(r))
    clock.now = clock() + timedelta(days=4)
    wait_progressing(rpc, fake_openai, before + 1)
    with closing(connect()) as database:
        assert database.execute(
            "SELECT t.status FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
            "WHERE c.origin_kind='check'"
        ).fetchall() == [("completed",)]

    rpc.call("rep.forget")  # allow-word: rep - the method's name

    with closing(connect()) as database:
        assert rows_holding(database, NAME) == {}
