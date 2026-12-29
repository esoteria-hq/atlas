"""A desktop may ask the two heaviest first reads for less, as T3 Code caps its first loads and
reads the rest on open."""

import random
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
    with closing(connect()) as database, transaction(database):
        task = seed.result_card(database, 0, now=clock().timestamp(), questions=3, steps=1)
    return task.id


def said(card: Json) -> list[tuple[str, str]]:
    return [(m["role"], m["text"]) for m in card["discussion"] if m["text"]]


def asked(number: int) -> list[tuple[str, str]]:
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

    assert [task["id"] for task in card["followups"]] == [going, whole[-1]["id"]]
    assert card["followups_left_out"] == 1
    assert len(rpc.call("execution.get", {"task_id": discussed})["card"]["followups"]) == 3


def test_a_desktop_that_doesnt_ask_still_lists_every_follow_up(rpc: Rpc, discussed: str) -> None:
    card = listed(rpc, discussed, discussion="newest")

    assert [task["status"] for task in card["followups"]] == ["completed"] * 3
    assert card["followups_left_out"] == 0


def _runs(rpc: Rpc, **params: object) -> tuple[Json, Json]:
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


NEWEST = {"run_results": False, "run_words": "start", "runs": "newest"}


def test_a_list_asked_for_the_newest_runs_carries_one_and_reads_the_rest_as_it_opens(
    rpc: Rpc, routine_runs: None
) -> None:
    whole, _ = _runs(rpc, run_results=False, run_words="start")

    light, _ = _runs(rpc, **NEWEST)
    opened, _ = _runs(rpc, run_results=False, run_words="start", routine_id=whole["id"])

    newest = whole["runs"][0]["id"]
    assert light == {
        **whole,
        "runs": whole["runs"][:1],
        "run_words": {newest: whole["run_words"][newest]},
        "checks": [check for check in whole["checks"] if check["task_id"] == newest],
        "runs_left_out": True,
    }
    assert opened == whole
    assert len(opened["runs"]) == 50 and not opened["runs_left_out"]


def test_a_list_of_the_newest_runs_keeps_each_run_still_going(rpc: Rpc, routine_runs: None) -> None:
    runs = [run["id"] for run in _runs(rpc)[0]["runs"]]
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (runs[7],))
        database.execute("UPDATE tasks SET status='running' WHERE id=?", (runs[30],))

    light, words = _runs(rpc, **NEWEST)

    assert [run["id"] for run in light["runs"]] == [runs[0], runs[7], runs[30]]
    assert set(words) == {runs[0], runs[7], runs[30]}


def test_the_newest_run_is_the_one_begun_last_not_the_one_due_last(
    rpc: Rpc, routine_runs: None
) -> None:
    runs = [run["id"] for run in _runs(rpc)[0]["runs"]]
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET created_at=(SELECT created_at+60 FROM tasks WHERE id=?) WHERE id=?",
            (runs[0], runs[3]),
        )

    light, _ = _runs(rpc, **NEWEST)

    assert [run["id"] for run in light["runs"]] == [runs[3]]


def test_a_routine_with_one_run_or_none_leaves_nothing_out(rpc: Rpc, routine_runs: None) -> None:
    with closing(connect()) as database, transaction(database):
        database.execute(
            "DELETE FROM routine_runs WHERE scheduled_at<"
            "(SELECT max(scheduled_at) FROM routine_runs)"
        )
    one, _ = _runs(rpc, **NEWEST)
    with closing(connect()) as database, transaction(database):
        database.execute("DELETE FROM routine_runs")
    none, _ = _runs(rpc, **NEWEST)

    assert (len(one["runs"]), one["runs_left_out"]) == (1, False)
    assert (none["runs"], none["runs_left_out"]) == ([], False)


def test_reading_one_routine_answers_that_one_alone(rpc: Rpc, clock: MovableClock) -> None:
    with closing(connect()) as database:
        seed.routines_year(database, now=clock().timestamp(), count=2)
    listed = [routine["id"] for routine in rpc.call("routine.list")["routines"]]

    assert len(listed) == 2
    for routine_id in listed:
        answer = rpc.call("routine.list", {"routine_id": routine_id})
        assert [routine["id"] for routine in answer["routines"]] == [routine_id]
    assert rpc.call("routine.list", {"routine_id": "gone"})["routines"] == []


# The engine takes up a ready or a running run itself, so of the unfinished only waiting stands.
STATUSES = ("waiting", "completed", "completed", "failed", "stopped")


@pytest.mark.parametrize("seed_number", range(6))
def test_the_light_list_and_one_routines_answer_say_what_the_whole_list_does(
    rpc: Rpc, clock: MovableClock, seed_number: int
) -> None:
    pick = random.Random(seed_number)
    now = clock().timestamp()
    with closing(connect()) as database:
        seed.routines_year(database, now=now, count=5)
        with transaction(database):
            for (task_id,) in database.execute("SELECT task_id FROM routine_runs").fetchall():
                begun = now - pick.randrange(20) * 3600
                database.execute(
                    "UPDATE tasks SET status=?,created_at=? WHERE id=?",
                    (pick.choice(STATUSES), begun, task_id),
                )
                database.execute(
                    "UPDATE routine_runs SET scheduled_at=? WHERE task_id=?",
                    (now - pick.randrange(30) * 3600, task_id),
                )
            for (routine_id,) in database.execute("SELECT id FROM routines").fetchall():
                database.execute(
                    "DELETE FROM routine_runs WHERE routine_id=? AND rowid % 52 >= ?",
                    (routine_id, pick.choice((0, 1, 2, 20, 52))),
                )
                if pick.random() < 0.5:
                    database.execute(
                        "INSERT INTO routine_runs(routine_id,scheduled_at,occurrence,skip_reason)"
                        " VALUES(?,?,'skipped','It was already running.')",
                        (routine_id, now - pick.randrange(30) * 3600),
                    )
    asked = {"run_results": False, "run_words": "start"}
    whole = rpc.call("routine.list", asked)
    light = rpc.call("routine.list", NEWEST)

    assert light["worth"] == whole["worth"]
    assert len(light["routines"]) == len(whole["routines"]) == 5
    for full, listed in zip(whole["routines"], light["routines"], strict=True):
        opened = rpc.call("routine.list", asked | {"routine_id": full["id"]})
        assert opened["routines"] == [full]
        newest = max(full["runs"], key=lambda run: run["created_at"], default=None)
        kept = [run for run in full["runs"] if run == newest or run["status"] == "waiting"]
        ids = {run["id"] for run in kept}
        assert listed == {
            **full,
            "runs": kept,
            "run_words": {key: said for key, said in full["run_words"].items() if key in ids},
            "checks": [check for check in full["checks"] if check["task_id"] in ids],
            "documents": {key: name for key, name in full["documents"].items() if key in ids},
            "runs_left_out": len(kept) < len(full["runs"]),
        }
