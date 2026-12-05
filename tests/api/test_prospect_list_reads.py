"""The prospect lists Atlas fills, as Sales' list view reads them: `prospect_list.list` says each
list's columns with how full they are, which one Atlas is filling now (a spend the user approved
on it is under way) and the cards waiting on the user's yes to fill one; `prospect_list.rows`
reads a page of its kept rows, each with its signal and its age."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import approvals, sessions
from atlas.store.db import connect
from atlas.store.prospects import Choice, Prospect, Research, choose, make_list, write_research
from tests.api.rpc import Rpc, RpcError

type Json = dict[str, Any]

MADE = 1_794_000_000.0
FOUND = MADE + 3_600
QUESTION = "Is the company hiring sales reps?"


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def chat(database: sqlite3.Connection) -> str:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt", now=MADE)
    return session_id


def spend(database: sqlite3.Connection, session_id: str, list_id: str, work: str) -> str:
    """A `credits.spend` card proposed on the list, waiting on the user's yes."""
    card = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="",
        kind="credits.spend",
        payload={"work": work, "list_id": list_id, "count": 3},
        summary=f"{work} for the list",
        now=MADE,
    )
    return card.id


def mid_fill(database: sqlite3.Connection) -> str:
    """ "RevOps heads": four people found, the third dropped, two emails in, one row researched;
    Atlas is getting the emails now and a research of it waits on the user's yes."""
    session_id = chat(database)
    made = make_list(
        database,
        name="RevOps heads",
        ask="RevOps heads at Series B companies",
        source="apollo",
        search={},
        people=[
            Prospect(
                "Sarah Chen", "Head of RevOps", "Wingtip", place="Austin, US", email="s@w.example"
            ),
            Prospect("Tom Okafor", "VP RevOps", "Globex", place="Lagos", email="t@g.example"),
            Prospect("Ann Dropped", "RevOps lead", "Initech"),
            Prospect("Priya Shah", "", "Fabrikam"),
        ],
        session_id=session_id,
        now=MADE,
    )
    list_id = made.list.id
    choose(database, list_id, Choice(rows=(3,)), "drop")
    found = Research(QUESTION, "Yes, two SDR roles", "Its careers page lists them", "careers")
    write_research(database, list_id, [(1, found)], now=FOUND)
    emails = spend(database, session_id, list_id, "apollo.emails")
    approvals.start_sending(
        database, emails, {"work": "apollo.emails", "list_id": list_id, "count": 3}, now=FOUND
    )
    return list_id


def quiet(database: sqlite3.Connection) -> str:
    """ "Fintech CFOs", made a day later: two people found and nothing else yet."""
    made = make_list(
        database,
        name="Fintech CFOs",
        ask="",
        source="apollo",
        search={},
        people=[Prospect("Dana Ortiz", "CFO", "Contoso"), Prospect("Lee Park", "CFO", "Fabrikam")],
        session_id=None,
        now=MADE + 86_400,
    )
    return made.list.id


def columns(listed: Json) -> dict[str, tuple[str, int, int, bool]]:
    return {
        column["id"]: (column["kind"], column["filled"], column["total"], column["filling"])
        for column in listed["columns"]
    }


def test_each_list_says_how_full_each_column_is_and_which_atlas_is_filling(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    filling = mid_fill(database)
    waiting = spend(database, chat(database), filling, "clay.research")
    empty = quiet(database)

    lists = rpc.call("prospect_list.list", {})["lists"]

    assert [listed["id"] for listed in lists] == [empty, filling]
    revops = lists[1]
    assert (revops["name"], revops["rows"], revops["created_at"]) == ("RevOps heads", 3, MADE)
    assert columns(revops) == {
        "name": ("given", 3, 3, False),
        "title": ("given", 2, 3, False),
        "company": ("given", 3, 3, False),
        "place": ("given", 2, 3, False),
        "email": ("filled", 2, 3, True),
        "signal": ("signal", 1, 3, False),
    }, "no phone was looked up or is being, so the sheet has no phone column"
    assert revops["waiting_card_ids"] == [waiting]
    assert [column["id"] for column in lists[0]["columns"]] == ["name", "title", "company", "email"]
    assert columns(lists[0])["email"] == ("filled", 0, 2, False)
    assert lists[0]["waiting_card_ids"] == []


def test_a_research_under_way_fills_the_signal_column(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    listed = quiet(database)
    card = spend(database, chat(database), listed, "clay.research")
    approvals.start_sending(database, card, {"work": "clay.research", "list_id": listed}, now=MADE)

    (fintech,) = rpc.call("prospect_list.list", {})["lists"]

    assert columns(fintech)["signal"] == ("signal", 0, 2, True)
    assert columns(fintech)["email"][3] is False
    assert fintech["waiting_card_ids"] == []


def test_a_settled_spend_is_neither_filling_nor_waiting(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    listed = quiet(database)
    card = spend(database, chat(database), listed, "apollo.emails")
    approvals.start_sending(database, card, {"work": "apollo.emails", "list_id": listed}, now=MADE)
    approvals.finish(database, card, "sent", problem=None, result_link=None)

    (fintech,) = rpc.call("prospect_list.list", {})["lists"]

    assert columns(fintech)["email"] == ("filled", 0, 2, False)
    assert fintech["waiting_card_ids"] == []


def test_no_list_reads_as_none(rpc: Rpc) -> None:
    assert rpc.call("prospect_list.list", {}) == {"lists": []}


def test_rows_are_the_kept_ones_with_each_signal_and_its_age(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    listed = mid_fill(database)

    read = rpc.call("prospect_list.rows", {"list_id": listed})

    assert read["total"] == 3
    assert [row["row"] for row in read["rows"]] == [1, 2, 4]
    first, second, _ = read["rows"]
    assert first == {
        "row": 1,
        "name": "Sarah Chen",
        "title": "Head of RevOps",
        "company": "Wingtip",
        "place": "Austin, US",
        "email": "s@w.example",
        "phone": "",
        "signal": {
            "question": QUESTION,
            "answer": "Yes, two SDR roles",
            "why": "Its careers page lists them",
            "at": FOUND,
        },
    }
    assert second["signal"] is None


def test_an_answer_found_before_its_time_was_kept_has_no_age(
    rpc: Rpc, database: sqlite3.Connection
) -> None:
    listed = mid_fill(database)
    database.execute("UPDATE prospect_rows SET research_at = NULL WHERE list_id = ?", (listed,))
    database.commit()

    first = rpc.call("prospect_list.rows", {"list_id": listed})["rows"][0]

    assert first["signal"]["answer"] == "Yes, two SDR roles"
    assert first["signal"]["at"] is None


def test_rows_are_read_a_page_at_a_time(rpc: Rpc, database: sqlite3.Connection) -> None:
    listed = mid_fill(database)

    read = rpc.call("prospect_list.rows", {"list_id": listed, "offset": 1, "limit": 1})

    assert read["total"] == 3
    assert [row["name"] for row in read["rows"]] == ["Tom Okafor"]


def test_rows_of_a_list_that_is_gone_are_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("prospect_list.rows", {"list_id": "pl_gone"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert refused.value.message == "That list doesn't exist."
