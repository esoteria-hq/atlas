"""A desktop may ask the two heaviest first reads for less, as T3 Code caps its first loads and
reads the rest on open: execution.list for each card's newest exchange of its discussion (the rest
comes with execution.get when the card opens) and only the follow-ups the card draws, routine.list
for each run's words once and only the start of a finished run's (the rest comes with
routine.run_words when its row opens). A desktop that doesn't ask, as 0.1.4 doesn't, gets
everything it got before."""

from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store.db import connect, transaction
from tests.api import heavy_profile as seed
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]


@pytest.fixture
def discussed(rpc: Rpc, clock: MovableClock) -> str:
    """A result card the user asked Atlas about three times."""
    with closing(connect()) as database, transaction(database):
        task = seed.result_card(database, 0, now=clock().timestamp(), questions=3, steps=1)
    return task.id


def said(card: Json) -> list[tuple[str, str]]:
    return [(m["role"], m["text"]) for m in card["discussion"] if m["text"]]


def asked(number: int) -> list[tuple[str, str]]:
    """The user's `number`th question about the card and Atlas's answer to it."""
    return [("rep", seed.prose(140, number)), ("atlas", seed.prose(900, number))]


def listed(rpc: Rpc, task_id: str, **params: object) -> Json:
    return next(c for c in rpc.call("execution.list", params)["cards"] if c["id"] == task_id)


def test_the_newest_exchange_lists_alone_and_says_how_much_was_left_out(
    rpc: Rpc, discussed: str
) -> None:
    whole = rpc.call("execution.get", {"task_id": discussed})["card"]

    card = listed(rpc, discussed, discussion="newest")

    assert said(card) == asked(2)
    assert card["discussion_left_out"] == len(whole["discussion"]) - len(card["discussion"]) > 0
    assert said(whole) == asked(0) + asked(1) + asked(2)
    assert whole["discussion_left_out"] == 0


def test_a_desktop_that_doesnt_ask_still_lists_the_whole_discussion(
    rpc: Rpc, discussed: str
) -> None:
    card = listed(rpc, discussed)

    assert said(card) == asked(0) + asked(1) + asked(2)
    assert card["discussion_left_out"] == 0


def test_a_card_with_no_discussion_lists_nothing_left_out(rpc: Rpc, clock: MovableClock) -> None:
    with closing(connect()) as database, transaction(database):
        task = seed.result_card(database, 1, now=clock().timestamp(), questions=0, steps=0)

    card = listed(rpc, task.id, discussion="newest")

    assert (card["discussion"], card["discussion_left_out"]) == ([], 0)


@pytest.fixture
def routine_runs(rpc: Rpc, clock: MovableClock) -> None:
    """A weekly routine's year of runs, each with a page of words."""
    with closing(connect()) as database:
        seed.routines_year(database, now=clock().timestamp(), count=1)


def test_routine_runs_words_come_once_when_asked(rpc: Rpc, routine_runs: None) -> None:
    routine = rpc.call("routine.list", {"run_results": False})["routines"][0]

    assert routine["runs"] and all(run["result"] == "" for run in routine["runs"])
    assert [routine["run_words"][run["id"]]["text"] for run in routine["runs"]] == [
        seed.prose(2_500, week) for week in range(len(routine["runs"]))
    ]


def test_a_desktop_that_doesnt_ask_still_gets_each_runs_result(
    rpc: Rpc, routine_runs: None
) -> None:
    routine = rpc.call("routine.list")["routines"][0]

    assert [run["result"] for run in routine["runs"]] == [
        routine["run_words"][run["id"]]["text"] for run in routine["runs"]
    ]
    assert routine["runs"][0]["result"] == seed.prose(2_500, 0)


def test_the_list_carries_the_follow_ups_still_going_and_the_newest(
    rpc: Rpc, discussed: str
) -> None:
    whole = rpc.call("execution.get", {"task_id": discussed})["card"]["followups"]
    going = whole[0]["id"]
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (going,))

    card = listed(rpc, discussed, discussion="newest", followups="live")

    # What the card draws of them: one still going, and the newest, which Ask Atlas waits on.
    assert [task["id"] for task in card["followups"]] == [going, whole[-1]["id"]]
    assert card["followups_left_out"] == 1
    assert len(rpc.call("execution.get", {"task_id": discussed})["card"]["followups"]) == 3


def test_a_desktop_that_doesnt_ask_still_lists_every_follow_up(rpc: Rpc, discussed: str) -> None:
    card = listed(rpc, discussed, discussion="newest")

    assert [task["status"] for task in card["followups"]] == ["completed"] * 3
    assert card["followups_left_out"] == 0


def _runs(rpc: Rpc, **params: object) -> tuple[Json, Json]:
    """The routine as listed with `params`, and its runs' words by run id."""
    routine = rpc.call("routine.list", params)["routines"][0]
    return routine, routine["run_words"]


def test_a_finished_runs_words_list_their_start_and_read_whole_when_it_opens(
    rpc: Rpc, routine_runs: None
) -> None:
    routine, words = _runs(rpc, run_results=False, run_words="start")

    for week, run in enumerate(routine["runs"]):
        start = words[run["id"]]
        whole = seed.prose(2_500, week)
        assert start["cut"] and start["text"] and whole.startswith(start["text"])
        assert len(start["text"]) < len(whole)
        opened = rpc.call("routine.run_words", {"routine_id": routine["id"], "task_id": run["id"]})
        assert opened["words"] == {"heading": None, "text": whole, "cut": False}


def test_a_run_still_going_lists_its_words_whole(rpc: Rpc, routine_runs: None) -> None:
    newest = rpc.call("routine.list")["routines"][0]["runs"][0]["id"]
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (newest,))

    _, words = _runs(rpc, run_results=False, run_words="start")

    assert words[newest] == {"heading": None, "text": seed.prose(2_500, 0), "cut": False}


def test_a_desktop_that_doesnt_ask_still_lists_each_runs_whole_words(
    rpc: Rpc, routine_runs: None
) -> None:
    routine, words = _runs(rpc, run_results=False)

    assert [words[run["id"]] for run in routine["runs"]] == [
        {"heading": None, "text": seed.prose(2_500, week), "cut": False}
        for week in range(len(routine["runs"]))
    ]


def test_a_run_of_another_routine_has_no_words_to_read(rpc: Rpc, routine_runs: None) -> None:
    routine = rpc.call("routine.list")["routines"][0]

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "routine.run_words", {"routine_id": "another", "task_id": routine["runs"][0]["id"]}
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
