"""The first reads for Home, approvals, routines and connectors stay within their budgets.

The desktop reads these ahead of each page while the window is idle. Raise a budget only for
something the page draws when it opens. The other first-read budget tests use the same rule.
"""

from typing import Any

from tests.api import heavy_profile as seed
from tests.api.first_read_budget import KB, sent
from tests.api.first_read_budget import database as database
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock


def said(card: Json) -> list[tuple[str, str]]:
    """Who said what in a listed card's discussion, as the card draws it."""
    return [(m["role"], m["text"]) for m in card["discussion"] if m["text"]]


def test_home_and_approvals_cards_stay_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    seed.busy_home(database, now=clock().timestamp())

    answer = rpc.call("execution.list", {"discussion": "newest", "followups": "live"})

    # 1,430 KB: each of its 400 tasks names the call that started it (`started_by`, about 8 KB),
    # so a helper's Take over card sits under the reply that asked for it.
    assert sent(answer) < 1_430 * KB
    assert len(answer["cards"]) == 200
    # What a listed card draws of its discussion until it opens: the newest exchange, who said
    # what, and how many earlier messages execution.get carries; of its follow-ups, the newest
    # (none is still going).
    card = answer["cards"][0]
    assert said(card) == [("rep", seed.prose(140, 4)), ("atlas", seed.prose(900, 4))]
    assert card["discussion_left_out"] == 8
    assert [task["status"] for task in card["followups"]] == ["completed"]
    assert card["followups_left_out"] == 4
    # A desktop that doesn't ask, as 0.1.4 doesn't, still lists each card's whole discussion.
    whole = rpc.call("execution.list")["cards"][0]
    assert said(whole) == [
        line
        for asked in range(5)
        for line in (("rep", seed.prose(140, asked)), ("atlas", seed.prose(900, asked)))
    ]


def test_waiting_cards_stay_within_budget(rpc: Rpc, database: Any, clock: MovableClock) -> None:
    seed.waiting_cards(database, now=clock().timestamp(), count=100)

    answer = rpc.call("approval.list", {"include_recent": True})

    assert sent(answer) < 460 * KB
    assert len(answer["cards"]) == 100


def test_a_years_routines_stay_within_budget(rpc: Rpc, database: Any, clock: MovableClock) -> None:
    seed.routines_year(database, now=clock().timestamp(), count=12)

    answer = rpc.call("routine.list", {"run_results": False, "run_words": "start"})

    assert sent(answer) < 670 * KB
    assert all(len(routine["runs"]) == 50 for routine in answer["routines"])
    # Each run's words as its row draws them closed, the rest read when the row opens.
    assert all(
        words["cut"] for routine in answer["routines"] for words in routine["run_words"].values()
    )
    assert all(len(routine["run_words"]) == 50 for routine in answer["routines"])
    # A desktop that doesn't ask, as 0.1.4 doesn't, still reads each run's result.
    whole = rpc.call("routine.list")["routines"][0]
    assert whole["runs"][0]["result"] == whole["run_words"][whole["runs"][0]["id"]]["text"] != ""


def test_the_connectors_list_stays_within_budget(rpc: Rpc) -> None:
    answer = rpc.call("connector.list")

    assert sent(answer) < 45 * KB
