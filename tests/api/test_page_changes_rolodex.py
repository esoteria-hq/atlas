"""pages.changed for the Rolodex: a page written names the Rolodex and nothing more, the first
fill beginning names it, and a Rolodex that can't be read names nothing until it can."""

from contextlib import closing

import pytest

from atlas.store import rolodex_pages as rolodex_page_store
from atlas.store import rolodex_readings
from atlas.store.db import connect
from atlas.store.rolodex_pages import write
from tests.api.document_records import atlas_s_own_work
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import cant_read, named_since, person, settled
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_a_rolodex_page_written_names_the_rolodex_and_nothing_more(rpc: Rpc) -> None:
    rpc.event()

    write([person("Dana Reyes")], by="atlas", why="reading")

    assert until(named_since(rpc, "rolodex"))
    assert quiet_for(2.5, named_since(rpc, "rolodex"))


def test_the_first_fill_beginning_names_the_rolodex(rpc: Rpc, clock: MovableClock) -> None:
    rpc.event()
    fill = atlas_s_own_work("Fill the Rolodex", clock.now)
    settled(rpc)

    with closing(connect()) as database:
        rolodex_readings.record(
            database,
            "first_fill",
            fill.id,
            day=clock.now.date().isoformat(),
            now=clock.now.timestamp(),
            mac_on_line=False,
        )

    assert until(named_since(rpc, "rolodex"))


def test_a_rolodex_that_cant_be_read_names_nothing_until_it_can(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.event()
    write([person("Dana Reyes")], by="atlas", why="reading")
    assert until(named_since(rpc, "rolodex"))

    with monkeypatch.context() as broken:
        broken.setattr(rolodex_page_store, "head", cant_read)
        write([person("Sam Okafor")], by="atlas", why="reading")
        assert quiet_for(2.5, named_since(rpc, "rolodex"))

    assert until(named_since(rpc, "rolodex"))
