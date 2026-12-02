"""pages.changed for What Atlas did (and Home's Results, which read the same Trail): a result
that went names it and nothing more, looking at it marks nothing seen, one that can't be read
names nothing until it can, and its slower cadence comes round on the engine's clock."""

from datetime import timedelta

import pytest

from atlas.api import page_changes
from atlas.store import trail_kept
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import cant_read, named_since, result_went, settled
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_a_result_that_went_names_what_atlas_did_and_nothing_more(
    rpc: Rpc, looks_often: None
) -> None:
    rpc.event()

    result_went()

    assert until(named_since(rpc, "trail"))
    assert quiet_for(2.5, named_since(rpc, "trail"))


def test_looking_at_what_atlas_did_marks_nothing_seen(rpc: Rpc, looks_often: None) -> None:
    result_went()
    assert until(named_since(rpc, "trail"))
    settled(rpc)

    results = rpc.call("trail.list", {"unseen_results": True})["records"]

    assert [record["seen"] for record in results] == [False]


def test_what_atlas_did_that_cant_be_read_names_nothing_until_it_can(
    rpc: Rpc, looks_often: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.event()

    with monkeypatch.context() as broken:
        broken.setattr(trail_kept, "kept", cant_read)
        result_went()
        assert quiet_for(2.5, named_since(rpc, "trail"))

    assert until(named_since(rpc, "trail"))


def test_what_atlas_did_is_looked_at_again_once_the_engines_clock_reaches_its_cadence(
    rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An hour, which no test waits out in real time: only moving the clock brings the look.
    monkeypatch.setattr(page_changes, "TRAIL_EVERY", 3600.0)
    assert until(named_since(rpc, "trail"))
    settled(rpc)

    result_went()
    clock.now += timedelta(seconds=3599)
    assert quiet_for(2.5, named_since(rpc, "trail"))
    clock.now += timedelta(seconds=1)

    assert until(named_since(rpc, "trail"))
