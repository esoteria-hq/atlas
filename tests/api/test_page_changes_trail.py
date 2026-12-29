"""pages.changed for What Atlas did (and Home's Results, which read the same Trail)."""

from datetime import timedelta

import pytest

from atlas.api import page_changes
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.page_change_cases import named_since, result_went, settled
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_what_atlas_did_is_looked_at_again_once_the_engines_clock_reaches_its_cadence(
    rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(page_changes, "TRAIL_EVERY", 3600.0)
    assert until(named_since(rpc, "trail"))
    settled(rpc)

    result_went()
    clock.now += timedelta(seconds=3599)
    assert quiet_for(2.5, named_since(rpc, "trail"))
    clock.now += timedelta(seconds=1)

    assert until(named_since(rpc, "trail"))
