"""An archived Open item stays closed through later occurrences of the same goal."""

from datetime import timedelta

from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.api.test_open_item_identity import initial, resolved
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def test_recurring_outcomes_keep_replay_protection_beyond_twenty_resolutions(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = resolved(fake_openai, rpc, session, "recurring-invoice-replay", "invoice-first")
    for occurrence in range(21):
        clock.now += timedelta(seconds=1)
        resolved(
            fake_openai,
            rpc,
            session,
            "recurring-invoice-replay",
            "invoice-later-" + str(occurrence),
        )

    replayed = perform(
        fake_openai, rpc, session, initial("recurring-invoice-replay", "invoice-first")
    )["item"]

    assert (replayed["id"], replayed["status"]) == (first["id"], "fulfilled")
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0
