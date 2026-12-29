"""trail.list words only the records of the page it answers, however long the Trail is, and each
record reads as it does when the whole Trail is worded."""

from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.store import rolodex_history, trail_kept
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.trail import Entry
from tests.api import trail_records as seed
from tests.api.rolodex_page_seeds import page
from tests.api.rpc import Rpc

type Json = dict[str, Any]

# The engine's own clock in these tests (`tests/fakes/provider_fixtures.clock`).
NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
HOUR = 3600.0


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def worded(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The ids of the cards and runs worded, in turn."""
    asked: list[str] = []
    whole = trail_kept.worded

    def counted(database: Any, ids: Iterable[str]) -> list[Entry]:
        asked.extend(ids := list(ids))
        return whole(database, ids)

    monkeypatch.setattr(trail_kept, "worded", counted)
    return asked


def email(n: int) -> Json:
    return {"to": [f"p{n}@acme.com"], "cc": [], "bcc": [], "subject": f"Terms {n}", "body": "Hi"}


def busy(database: Any) -> None:
    """120 records over cards, runs and memory, three at each hour."""
    session = seed.chat(database, "Acme pilot", now=NOW - 200 * HOUR)
    friday = seed.routine(database, "Friday review", now=NOW - 200 * HOUR)
    for n in range(40):
        at = NOW - n * HOUR
        seed.decided(database, session, "email.send", email(n), now=at)
        seed.routine_run(database, friday, now=at, result=f"Reviewed {n}")
        seed.remembered(f"The user likes tea {n}", session_id=session, at=at)


def every_page(rpc: Rpc, **params: Any) -> list[Json]:
    records: list[Json] = []
    before = None
    while True:
        answer = rpc.call("trail.list", {**params, "before": before})
        records += answer["records"]
        if (before := answer["next"]) is None:
            return records


def test_a_page_words_no_more_than_itself(rpc: Rpc, database: Any, worded: list[str]) -> None:
    busy(database)

    answer = rpc.call("trail.list", {"kind": "did", "limit": 10})

    assert len(answer["records"]) == 10 and answer["next"] is not None
    assert answer["counts"] == {"made": 0, "did": 80, "learned": 40}
    assert len(worded) <= 11


def test_every_page_in_turn_holds_each_record_once_in_order(rpc: Rpc, database: Any) -> None:
    busy(database)

    records = every_page(rpc, limit=7)

    assert len({record["id"] for record in records}) == len(records) == 120
    order = [(record["at"], record["id"]) for record in records]
    assert order == sorted(order, reverse=True)
    whole = {entry.id: entry.text for entry in trail_kept.kept(database, UTC)}
    assert {r["id"]: r["text"] for r in records if r["kind"] == "did"} == whole


def test_a_search_finds_words_past_the_newest_records(rpc: Rpc, database: Any) -> None:
    busy(database)

    found = every_page(rpc, words="terms 39", limit=5)

    assert [record["text"] for record in found] == ["Emailed p39@acme.com: Terms 39"]


def test_the_rolodexs_changes_are_read_again_only_once_one_lands(
    rpc: Rpc, database: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[int] = []
    history = rolodex_history.history

    def counted(path: str | None = None, limit: int = 50) -> list[rolodex_history.Commit]:
        reads.append(limit)
        return history(path, limit)

    def updated() -> set[str]:
        records = rpc.call("trail.list", {"kind": "learned"})["records"]
        return {r["text"] for r in records if r["origin"] == "rolodex"}

    page("people/lena-ito.md", name="Lena Ito", handles=["lena@acme.com"])
    monkeypatch.setattr(rolodex_history, "history", counted)
    first = updated()
    assert (first, len(reads)) == (updated(), len(reads))

    write(
        [
            Change(
                "people/sam-roe.md",
                "---\nkind: person\nname: Sam Roe\nupdated: 2026-10-23\n---\n\n# Sam Roe\n"
                "\nUncertainties: none.\n",
            )
        ],
        by="atlas",
        why="met",
        from_code=True,
    )

    assert "Updated Sam Roe's page" in updated() - first
