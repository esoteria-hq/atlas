"""How long Glances are kept and how they are forgotten, over /ws
(.scratch/glances/issues/07-glances-are-kept-90-days-and-forgotten-when-asked.md): a daily prune
deletes those older than 90 days; Forget (`memory.forget`) takes a topic out of them; Forget
everything (`rep.forget`) deletes every one; export (`rep.export`) holds them, by the user's day.
Each leaves search finding only what is kept
(docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md)."""

import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.api.test_ws_glances import LATE_ON_THE_8TH, PRICING, WHATSAPP, asked, send
from tests.api.test_ws_glances import in_kolkata as in_kolkata
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def _found(fake_openai: FakeOpenAI, rpc: Rpc, query: str) -> list[str]:
    result = asked(fake_openai, rpc, "SearchGlances", {"query": query})
    return sorted(str(match["id"]) for match in result["glances"])


def _indexed(database: sqlite3.Connection, word: str) -> list[int]:
    """The Glances the full-text index still names for `word`."""
    return [
        row[0]
        for row in database.execute(
            "SELECT rowid FROM glances_fts WHERE glances_fts MATCH ?", (f'"{word}"',)
        )
    ]


def _kept(database: sqlite3.Connection) -> list[str]:
    return sorted(row[0] for row in database.execute("SELECT id FROM glances"))


def _until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def test_a_daily_prune_deletes_glances_older_than_90_days_and_their_index(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    tomorrow = clock.now + timedelta(days=1, minutes=1)
    old = {
        **WHATSAPP,
        "id": "g-old",
        "taken_at": (tomorrow - timedelta(days=91)).timestamp(),
        "text": "Quarterly forecast for Initech, draft three",
    }
    nearly = {
        **WHATSAPP,
        "id": "g-nearly",
        "taken_at": (tomorrow - timedelta(days=89)).timestamp(),
        "text": "Renewal notes for Umbrella, call Friday",
    }
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, old, nearly)

    clock.now = tomorrow

    def pruned() -> bool:
        with closing(connect()) as database:
            return "g-old" not in _kept(database)

    _until(pruned, "the day's prune")
    with closing(connect()) as database:
        assert _kept(database) == ["g-1", "g-nearly"]
        assert _indexed(database, "initech") == []
    assert _found(fake_openai, rpc, "forecast") == []
    assert _found(fake_openai, rpc, "renewal") == ["g-nearly"]


def test_forget_takes_the_topic_out_of_glances_and_leaves_the_rest(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, WHATSAPP)

    forgot = rpc.call("memory.forget", {"text": "Globex team plan costs $40 a seat"})

    assert forgot["still_in"] == []
    with closing(connect()) as database:
        assert _kept(database) == ["g-2"]
        assert _indexed(database, "team") == []
        # The "don't relearn" marker keeps the topic's label alone.
        assert rows_holding(database, "a seat per month") == {}
    assert _found(fake_openai, rpc, "globex") == ["g-2"]


def test_export_holds_every_glance_grouped_by_the_users_day(client: TestClient, rpc: Rpc) -> None:
    that_night = {**WHATSAPP, "id": "g-3", "taken_at": LATE_ON_THE_8TH + 600}
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, that_night, PRICING, WHATSAPP)

    exported = rpc.call("rep.export")["glances"]

    assert [(day["day"], [g["id"] for g in day["glances"]]) for day in exported] == [
        ("2026-10-09", ["g-1", "g-3"]),
        ("2026-10-07", ["g-2"]),
    ]
    assert exported[0]["glances"][0] == {
        key: PRICING[key] for key in ("id", "taken_at", "app", "bundle_id", "title", "url", "text")
    }


def test_forget_everything_deletes_every_glance_and_a_new_one_is_kept_after(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, WHATSAPP)

        rpc.call("rep.forget")

        with closing(connect()) as database:
            assert _kept(database) == []
            assert rows_holding(database, "a seat per month") == {}
            assert rows_holding(database, "pricing call to Friday") == {}
        afterwards = {
            **PRICING,
            "id": "g-after",
            "title": "Initech",
            "url": "https://initech.example/terms",
            "text": "Initech renewal terms, signed",
        }
        assert send(rpc, afterwards) == {"kept": 1}
    assert _found(fake_openai, rpc, "renewal") == ["g-after"]
    assert _found(fake_openai, rpc, "globex") == []


def test_forgetting_a_name_takes_every_glance_that_mentions_it_in_any_case(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    call = {**WHATSAPP, "id": "g-call", "title": "Calendar", "text": "call with Dana re pricing"}
    profile = {
        **PRICING,
        "id": "g-profile",
        "title": "Contacts",
        "url": "https://crm.example/people/dana",
        "text": "Notes for the week",
    }
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, WHATSAPP, call, profile)

    forgot = rpc.call("memory.forget", {"text": "Dana"})

    assert forgot["still_in"] == []
    with closing(connect()) as database:
        assert _kept(database) == ["g-1"]
    assert _found(fake_openai, rpc, "dana") == []


def test_forgetting_a_line_takes_the_glances_holding_most_of_its_words_anywhere(
    client: TestClient, rpc: Rpc
) -> None:
    spread = {
        **WHATSAPP,
        "id": "g-spread",
        "text": "Priya: big news\nWe're moving the team next month\nThe new office is in Lisbon",
    }
    weather = {**PRICING, "id": "g-weather", "title": "Weather", "text": "Lisbon, sunny, 24°C"}
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, spread, weather)

    forgot = rpc.call("memory.forget", {"text": "Priya is moving to Lisbon"})

    assert forgot["still_in"] == []
    with closing(connect()) as database:
        assert _kept(database) == ["g-1", "g-weather"]


def test_a_glance_on_a_forgotten_topic_that_arrives_after_the_forget_is_not_kept(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("memory.forget", {"text": "Dana"})
    # Taken before the Forget, waiting in the Mac's outbox until now.
    on_the_way = {**WHATSAPP, "id": "g-call", "title": "Calendar", "text": "call with DANA"}

    with mac_on_the_line(client, "mac_glances"):
        assert send(rpc, PRICING, WHATSAPP, on_the_way) == {"kept": 1}

    with closing(connect()) as database:
        assert _kept(database) == ["g-1"]
        assert rows_holding(database, "call with DANA") == {}
    assert _found(fake_openai, rpc, "dana") == []

    rpc.call("memory.remove_marker", {"id": rpc.call("memory.markers")["markers"][0]["id"]})
    with mac_on_the_line(client, "mac_glances"):
        assert send(rpc, on_the_way) == {"kept": 1}  # brought back, so kept again
