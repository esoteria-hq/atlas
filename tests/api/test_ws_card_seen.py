"""Seen over /ws: card.seen keeps when each card the desktop reports first came on screen, an
Atlas card by its task id and an approval card by its id, and a report sent again changes
nothing (.scratch/proactivity-lessons/spec.md, The Cards log)."""

from contextlib import closing
from datetime import timedelta

import pytest

from atlas.store import card_seen
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock


def seen(*cards: card_seen.SeenCard) -> dict[card_seen.SeenCard, float]:
    with closing(connect()) as database:
        return card_seen.first_seen(database, cards)


def test_the_first_time_each_card_was_on_screen_is_kept(rpc: Rpc, clock: MovableClock) -> None:
    first = clock().timestamp()
    rpc.call(
        "card.seen",
        {
            "cards": [
                {"card_id": "task-1", "card": "atlas"},
                {"card_id": "card-1", "card": "approval"},
            ]
        },
    )
    clock.now += timedelta(minutes=5)
    rpc.call(
        "card.seen",
        {"cards": [{"card_id": "task-1", "card": "atlas"}, {"card_id": "task-2", "card": "atlas"}]},
    )

    assert seen(("task-1", "atlas"), ("card-1", "approval"), ("task-2", "atlas")) == {
        ("task-1", "atlas"): first,
        ("card-1", "approval"): first,
        ("task-2", "atlas"): first + 300,
    }


def test_an_atlas_card_and_an_approval_card_with_the_same_id_are_two_cards(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.call("card.seen", {"cards": [{"card_id": "same", "card": "atlas"}]})
    clock.now += timedelta(minutes=1)
    rpc.call("card.seen", {"cards": [{"card_id": "same", "card": "approval"}]})

    marks = seen(("same", "atlas"), ("same", "approval"))
    assert marks[("same", "approval")] - marks[("same", "atlas")] == 60


@pytest.mark.parametrize(
    "cards",
    [[], [{"card_id": "task-1", "card": "chat"}], [{"card_id": "", "card": "atlas"}]],
)
def test_a_report_of_no_cards_or_a_card_of_no_kind_is_refused(
    rpc: Rpc, cards: list[dict[str, str]]
) -> None:
    with pytest.raises(RpcError):
        rpc.call("card.seen", {"cards": cards})
