"""A waiting card says when it leaves Needs you only when its time is real (V62): the moment its
work set ("before the 16:00 slot") or its Open item's deadline, as Grok Bot shows time left only
on an offer with a real limit ("Price good for {duration}", its study's
prompts/real-system-prompt/cards/CARD-TYPES.md:71); the end of the user's working day, which
every card has, is never said."""

from contextlib import closing
from datetime import timedelta
from typing import Any

from atlas import config
from atlas.store import card_moments
from atlas.store.db import connect
from tests.api.card_drafts import a_card_with_a_draft
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def _ends(rpc: Rpc, card: str, draft: str) -> tuple[Any, Any]:
    """The end the work's card and its waiting draft each carry."""
    work = rpc.call("execution.get", {"task_id": card})["card"]
    [shown] = [each for each in rpc.call("approval.list")["cards"] if each["id"] == draft]
    return work["ends"], shown["ends"]


def test_a_card_its_work_set_a_moment_for_says_when_and_why(rpc: Rpc, clock: MovableClock) -> None:
    config.save_rep_timezone("UTC")
    card, draft, _ = a_card_with_a_draft(clock.now)
    until_at = (clock.now + timedelta(hours=2)).timestamp()
    with closing(connect()) as database:
        card_moments.keep(database, card, until_at, "before the 16:00 slot")
        database.commit()

    end = {"at": until_at, "why": "before the 16:00 slot", "by": "own"}
    assert _ends(rpc, card, draft) == (end, end)


def test_a_card_whose_item_has_a_deadline_says_it(rpc: Rpc, clock: MovableClock) -> None:
    config.save_rep_timezone("UTC")
    card, draft, item = a_card_with_a_draft(clock.now)
    deadline = (clock.now + timedelta(hours=3)).timestamp()
    with closing(connect()) as database:
        database.execute("UPDATE open_items SET deadline=? WHERE id=?", (deadline, item))
        database.commit()

    end = {"at": deadline, "why": "its Open item's deadline", "by": "deadline"}
    assert _ends(rpc, card, draft) == (end, end)


def test_a_card_that_only_lasts_the_working_day_says_nothing(rpc: Rpc, clock: MovableClock) -> None:
    config.save_rep_timezone("UTC")
    card, draft, _ = a_card_with_a_draft(clock.now)

    assert _ends(rpc, card, draft) == (None, None)
