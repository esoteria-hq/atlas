"""What each page's first reads send stays within a budget on a busy user's profile
(`heavy_profile.py`), as T3 Code's transfer budget test holds its cold open: a read that grows past
its budget fails here, before a desktop waits on it. The desktop reads these ahead of every page
(`desktop/src/renderer/app/page-reads.ts`), one after another while the window is idle.

A budget is a ceiling, not an expected value: it was set at what the read sent on that profile
with about a quarter more for ordinary growth. Raise one only for something the page draws when it
opens; anything else waits for the user to open it."""

import json
import time
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.store import open_items
from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api import heavy_profile as seed
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]

KB = 1_000
MB = 1_000_000


def sent(answer: Json | list[Json]) -> int:
    """The answer's size in bytes as the engine encodes it on the socket."""
    return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False).encode())


def said(card: Json) -> list[tuple[str, str]]:
    """Who said what in a listed card's discussion, as the card draws it."""
    return [(m["role"], m["text"]) for m in card["discussion"] if m["text"]]


@pytest.fixture
def database(rpc: Rpc) -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def test_home_and_approvals_cards_stay_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    seed.busy_home(database, now=clock().timestamp())

    answer = rpc.call("execution.list", {"discussion": "newest", "followups": "live"})

    # 1,445 KB: each of its 400 tasks names the call that started it (`started_by`, about 8 KB),
    # so a helper's Take over card sits under the reply that asked for it; each task and card names
    # its work area (`area`, about 8 KB), which places the card on an area page as it opens.
    assert sent(answer) < 1_445 * KB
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


def test_a_year_of_documents_stays_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    seed.documents_year(database, now=clock().timestamp())

    answer = rpc.call("document.list")

    assert sent(answer) < 70 * KB
    # A week of briefs and a month of the chats' documents, of the year's 2,000.
    assert len(answer["documents"]) <= 130


def test_a_year_of_what_atlas_did_stays_within_budget(rpc: Rpc, database: Any) -> None:
    # The Trail reads the wall clock, not the engine's (trail_handlers.list_trail).
    now = time.time()
    seed.decided_year(database, now=now - 3_600, per_day=4)
    seed.results_today(database, now=now - 60, count=40)

    first = rpc.call("trail.list", {})
    results = rpc.call("trail.list", {"before": None, "unseen_results": True})

    assert sent(first) < 155 * KB
    assert len(first["records"]) == 50 and first["next"] is not None
    assert sent(results) < 125 * KB
    assert (len(results["records"]), results["next"]) == (40, None)
    assert sent(rpc.call("financial.summary", {})) < 1 * KB
    assert sent(rpc.call("worth.tally", {})) < 1 * KB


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


def test_a_full_rolodex_stays_within_budget(rpc: Rpc) -> None:
    seed.rolodex(people=2_000, companies=300)

    # What the Rolodex opens on: Everyone's first rows, every tab's count and Within reach's four.
    answer = rpc.call("rolodex.pages", {"tab": "all", "limit": 50, "reach": 4})

    assert sent(answer) < 29 * KB
    assert len(answer["pages"]) == 50
    assert answer["more"] is True


def test_a_long_chats_newest_page_stays_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    now = clock().timestamp()
    chat = seed.long_chat(database, now=now, turns=300)
    streamed = seed.long_streamed_chat(database, now=now, turns=300)

    page = rpc.call("session.history", {"session_id": chat, "turns": 100, "before": None})
    old = rpc.call("session.history", {"session_id": streamed, "turns": 100, "before": None})

    assert sent(page) < 405 * KB
    assert len(page["messages"]) == 200 and page["older"] is not None
    # A chat from before SendToUser sends each step with its arguments.
    assert sent(old) < 1_200 * KB
    assert len(old["messages"]) == 200


def test_the_connectors_list_stays_within_budget(rpc: Rpc) -> None:
    answer = rpc.call("connector.list")

    assert sent(answer) < 45 * KB


def test_the_area_pages_own_reads_stay_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    now = clock().timestamp()
    for n in range(60):
        open_items.add(
            database,
            {
                "goal_key": f"item-{n}",
                "text": seed.prose(120, n),
                "done_when": seed.prose(200, n),
                "waiting_on": "them",
                "people": ["Dana Reyes", "Sam Wu", "Priya Shah"],
                "check_at": now + seed.DAY,
                "deadline": now + 3 * seed.DAY,
            },
            evidence="Seeded.",
            task_id="chat",
            now=now - n * 600,
        )
    for n in range(25):
        make_list(
            database,
            name=f"List {n}",
            ask=seed.prose(200, n),
            source="apollo",
            search={},
            people=[Prospect(f"Person {i}", "Head of RevOps", "Wingtip") for i in range(40)],
            session_id=None,
            now=now - n * 600,
        )
    database.commit()

    starts = rpc.call("can.list", {"area": "sales"})
    items = rpc.call("open_item.list", {"limit": 50})
    lists = rpc.call("prospect_list.list", {})

    assert sent(starts) < 6 * KB
    assert sent(items) < 24 * KB
    assert len(items["items"]) == 50
    assert sent(lists) < 12 * KB
    assert len(lists["lists"]) == 25


def test_a_week_of_routines_running_all_day_stays_within_budget(rpc: Rpc) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    for n in range(12):
        name = f"Watch the inbox {n}"
        trigger = {"kind": "schedule", "cron": "*/5 * * * *"}
        rpc.call("routine.save", {"name": name, "instruction": name, "trigger": trigger})

    answer = rpc.call("routine.upcoming", {"days": 7})

    # 58 KB: each routine's first four runs a day, of the 288 it has.
    assert sent(answer) < 58 * KB
    assert all(len(day["runs"]) == 12 * 4 for day in answer["days"])


def test_the_templates_on_a_full_rolodex_stay_within_budget(rpc: Rpc) -> None:
    seed.rolodex(people=2_000, companies=300)

    answer = rpc.call("routine.templates")

    # 13 KB: each template's whole instruction, and the two Atlas suggests on such a Rolodex with
    # theirs.
    assert sent(answer) < 13 * KB
    assert len(answer["templates"]) == 10
    assert len([t for t in answer["templates"] if t["suggestion"]]) == 2
