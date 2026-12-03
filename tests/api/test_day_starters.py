"""The day's starters a new chat offers (`starters.today`): written ahead by one side call from what
Atlas knows of the user and their day, read at once whatever the model is doing, each from-the-day
starter shown only while the fact it rests on stands, at most one call every ten minutes, none
kept when the call fails, and none after Forget everything."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config
from atlas.api import day_starters
from atlas.api.day_starters import INSTRUCTIONS, MIN_INTERVAL, RETRY_AFTER
from atlas.api.page_suggestions import INSTRUCTIONS as CHIPS
from atlas.store import approvals, heartbeat_file, suggestion_events
from atlas.store import day_starters as store_starters
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.suggestion_events import STARTERS
from tests.api.document_records import work
from tests.api.memory_calls import write_entries
from tests.api.page_ground_seeds import a_draft, drafted
from tests.api.rpc import Json, Rpc
from tests.api.test_page_grounds import a_meeting
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, conversation
from tests.fakes.side_calls import is_day_starters_call
from tests.waits import quiet_for, until

NOW = datetime(2026, 11, 18, 10, tzinfo=UTC)
MEETING = "Wednesday 18 November, 10:05 am Keel renewal, with dana@keelmarine.com"
PREP: Json = {
    "icon": "target",
    "words": "Prep me for the Keel renewal with Dana",
    "line": "Your 10:05 am today",
    "rests_on": MEETING,
}
INVESTOR_UPDATE: Json = {
    "icon": "mail",
    "label": "Draft an investor update",
    "starts": "Draft an investor update about",
}
SHOWN_PREP: Json = {k: v for k, v in PREP.items() if k != "rests_on"}
SHOWN_TRY: Json = {**INVESTOR_UPDATE, "starts": "Draft an investor update about "}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(NOW)


@pytest.fixture(autouse=True)
def the_users_day(isolated_home: Path) -> None:
    config.save_rep_timezone("UTC")
    write_entries(isolated_home, "USER.md", "Rowan is a founder and engineer, not in sales.")
    with closing(connect()) as database:
        save_connection(
            database, provider="google", address="me@example.com", name="Me", scopes=(), now=1.0
        )
        a_meeting(database, "Keel renewal", NOW + timedelta(minutes=5), "dana@keelmarine.com")


@pytest.fixture
def database(client: Any) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def starters_asked(fake: FakeOpenAI) -> list[Json]:
    return [r for r in fake.side_requests if is_day_starters_call(r)]


def written(fake: FakeOpenAI, *from_day: Json, to_try: tuple[Json, ...] = ()) -> None:
    fake.reply({"from_day": list(from_day), "to_try": list(to_try)}, when=is_day_starters_call)


def read_once_written(rpc: Rpc) -> Json:
    """The starters once Atlas has written them."""
    return until(lambda: (got := rpc.call("starters.today")) and not got["preparing"] and got)


def test_a_read_never_waits_and_two_reads_in_a_row_make_one_call(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    hold = Hold()
    fake_openai.reply(
        hold, {"from_day": [PREP], "to_try": [INVESTOR_UPDATE]}, when=is_day_starters_call
    )

    assert rpc.call("starters.today") == {
        "from_day": [],
        "to_try": [],
        "written": False,
        "preparing": True,
        "again_in": None,
    }
    hold.wait_reached()
    # Still writing: the second read waits on nothing and asks for nothing more.
    assert rpc.call("starters.today") == {
        "from_day": [],
        "to_try": [],
        "written": False,
        "preparing": True,
        "again_in": None,
    }
    hold.release()

    assert read_once_written(rpc) == {
        "from_day": [SHOWN_PREP],
        "to_try": [SHOWN_TRY],
        "written": True,
        "preparing": False,
        "again_in": None,
    }
    assert len(starters_asked(fake_openai)) == 1


def test_the_call_reads_the_user_and_their_day_and_assumes_no_job(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    written(fake_openai)

    read_once_written(rpc)

    sent = str(conversation(starters_asked(fake_openai)[0]))
    assert "Memory: Rowan is a founder and engineer, not in sales." in sent
    assert f"Meeting still to come today: {MEETING}" in sent
    assert "now 10:00 am" in sent
    assert "salesperson" not in INSTRUCTIONS
    assert "never assume a job" in INSTRUCTIONS
    assert "Never offer to prepare what is prepared already" in INSTRUCTIONS
    assert "never what a latest chat already asked for" in INSTRUCTIONS


def test_the_starters_are_told_what_the_chips_are_of_someone_left_out() -> None:
    """The review on 2026-11-19 (F5): the starters' prompt did not forbid a draft to someone Left
    out, as the chips' does."""
    left_out = "Never suggest a draft or message to someone Left out: Atlas drafts nothing to them."

    assert left_out in " ".join(CHIPS.split())
    assert left_out in " ".join(INSTRUCTIONS.split())


def test_a_starter_resting_on_no_fact_of_the_day_is_never_shown(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    invented = {**PREP, "words": "Prep me for the board meeting", "rests_on": "15:00 Board"}
    written(fake_openai, invented, PREP)

    assert read_once_written(rpc)["from_day"] == [SHOWN_PREP]


def test_a_meeting_that_starts_takes_its_starter_and_ten_minutes_pass_before_the_next_call(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    written(fake_openai, PREP, to_try=(INVESTOR_UPDATE,))
    read_once_written(rpc)

    clock.now = NOW + timedelta(minutes=6)  # the meeting has started

    assert rpc.call("starters.today") == {
        "from_day": [],
        "to_try": [SHOWN_TRY],
        "written": True,
        "preparing": False,
        "again_in": MIN_INTERVAL - 6 * 60,
    }
    assert quiet_for(0.5, lambda: len(starters_asked(fake_openai)) > 1)

    written(fake_openai)
    clock.now = NOW + timedelta(seconds=MIN_INTERVAL)
    assert rpc.call("starters.today")["preparing"] is True
    until(lambda: len(starters_asked(fake_openai)) == 2)
    assert read_once_written(rpc) == {
        "from_day": [],
        "to_try": [],
        "written": True,
        "preparing": False,
        "again_in": None,
    }


def test_a_new_memory_line_asks_again_after_a_minute_not_ten(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    """Live 2026-11-18 a new user's first read kept empty starters, and once their memory filled
    the new chat showed the fixed lines for ten minutes."""
    written(fake_openai, PREP)
    read_once_written(rpc)

    write_entries(isolated_home, "USER.md", "Rowan runs the platform team.")
    assert rpc.call("starters.today")["written"] is False
    assert len(starters_asked(fake_openai)) == 1

    written(fake_openai, PREP)
    clock.now = NOW + timedelta(seconds=RETRY_AFTER)
    assert rpc.call("starters.today")["preparing"] is True
    assert read_once_written(rpc)["from_day"] == [SHOWN_PREP]
    assert len(starters_asked(fake_openai)) == 2


def test_a_read_says_when_starters_it_is_owed_may_be_written(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    """Live 2026-11-18 a new chat opened within a minute of a new memory line showed the fixed
    lines, read nothing again, and showed Atlas's starters only on the next visit."""
    written(fake_openai, PREP)
    assert read_once_written(rpc)["again_in"] is None

    write_entries(isolated_home, "USER.md", "Rowan runs the platform team.")
    clock.now = NOW + timedelta(seconds=20)
    read = rpc.call("starters.today")
    assert (read["written"], read["preparing"]) == (False, False)
    assert read["again_in"] == pytest.approx(RETRY_AFTER - 20, abs=1)

    written(fake_openai, PREP)
    clock.now = NOW + timedelta(seconds=RETRY_AFTER)
    assert rpc.call("starters.today")["preparing"] is True
    assert read_once_written(rpc)["again_in"] is None


def test_with_the_model_off_a_read_says_nothing_will_come(isolated_home: Path) -> None:
    with closing(connect()) as database:
        read = day_starters.today(database, None, cast(Any, None), now=NOW)

    assert (read.written, read.preparing, read.again_in) == (False, False, None)


def shown_on(database: sqlite3.Connection, label: str, *days_ago: int) -> None:
    for ago in days_ago:
        at = NOW - timedelta(days=ago)
        suggestion_events.shown(
            database, STARTERS, [label], day=at.date().isoformat(), now=at.timestamp()
        )


def test_a_starter_ignored_is_never_returned_and_the_call_is_told_so(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection
) -> None:
    shown_on(database, PREP["words"], 1, 2, 3)
    shown_on(database, "Draft an investor update", 1, 2, 3)
    written(fake_openai, PREP, to_try=(INVESTOR_UPDATE,))

    assert read_once_written(rpc)["from_day"] == []
    assert rpc.call("starters.today")["to_try"] == []
    sent = str(conversation(starters_asked(fake_openai)[0]))
    assert f"Ignored, never offer: {PREP['words']}" in sent


def test_a_pick_is_told_to_the_next_call_and_prepares_no_starters_itself(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    database.execute("DELETE FROM meetings")
    written(fake_openai, to_try=(INVESTOR_UPDATE,))
    read_once_written(rpc)

    rpc.call(
        "suggestion.picked",
        {
            "place": {"kind": "starters", "id": ""},
            "label": INVESTOR_UPDATE["label"],
            "ask": SHOWN_TRY["starts"],
            "how": "click",
            "request_key": "pick-1",
        },
    )
    clock.now = NOW + timedelta(seconds=MIN_INTERVAL)
    read = rpc.call("starters.today")
    assert read["to_try"] == [SHOWN_TRY]
    assert read["preparing"] is False
    assert len(starters_asked(fake_openai)) == 1

    write_entries(isolated_home, "USER.md", "Rowan runs the platform team.")
    written(fake_openai, to_try=(INVESTOR_UPDATE,))
    assert rpc.call("starters.today")["preparing"] is True
    until(lambda: len(starters_asked(fake_openai)) == 2)
    sent = str(conversation(starters_asked(fake_openai)[1]))
    assert f"Picked lately: {INVESTOR_UPDATE['label']}" in sent
    assert database.execute(
        "SELECT place_kind, how FROM suggestion_events WHERE event = 'picked'"
    ).fetchall() == [("starters", "click")]


def test_a_waiting_draft_decided_takes_its_starter(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection
) -> None:
    task = work("job", "Email Dana", NOW)
    card = approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="me@example.com",
        kind="email.send",
        payload={"to": ["dana@keelmarine.com"], "subject": "Terms", "body": "Here."},
        summary="Email Dana Kim: Terms",
        now=NOW.timestamp(),
    )
    look = {
        "icon": "mail",
        "words": "Go over my draft to Dana about the terms",
        "line": "Your draft to Dana is waiting",
        "rests_on": 'Email Dana Kim: Terms; it says: subject "Terms", body "Here."',
    }
    written(fake_openai, look, PREP)
    assert len(read_once_written(rpc)["from_day"]) == 2

    approvals.dismiss(database, card.id, now=NOW.timestamp())

    assert rpc.call("starters.today")["from_day"] == [SHOWN_PREP]


def test_a_starter_on_a_chats_draft_says_that_chat_and_never_needs_you(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection
) -> None:
    """The verdict on `db1c5203` (finding 3): a draft Atlas wrote in a chat was a day line "in
    Needs you", a starter said "Drafted and waiting in Needs you", and once Needs you was empty
    it said "Nothing is stopping Atlas." and offered that starter. The empty Needs you says the
    first starter, so none may say Needs you about a card Needs you does not show."""
    chat = "Introduce Luis Moreno to Dana"
    a_draft(database, "dana@keelmarine.com", "Email Dana Kim: Luis Moreno", chat=chat)
    terms = a_draft(database, "dana@keelmarine.com", "Email Dana Kim: Terms")
    in_chat = f"Draft waiting in the chat “{chat}”: {drafted('Email Dana Kim: Luis Moreno')}"
    on_chat: Json = {
        "icon": "mail",
        "words": "Go over the Luis Moreno intro to Dana with me",
        "line": f"Waiting in your chat “{chat}”",
        "rests_on": in_chat,
    }
    said_needs_you: Json = {**on_chat, "words": "Review the intro", "line": "Waiting in Needs you"}
    on_needs_you: Json = {
        "icon": "mail",
        "words": "Go over my draft to Dana about the terms",
        "line": "Waiting on your look in Needs you",
        "rests_on": drafted("Email Dana Kim: Terms"),
    }
    written(fake_openai, said_needs_you, on_chat, on_needs_you)

    shown = [{k: v for k, v in one.items() if k != "rests_on"} for one in (on_chat, on_needs_you)]
    assert read_once_written(rpc)["from_day"] == shown
    sent = str(conversation(starters_asked(fake_openai)[0]))
    assert f"Already prepared: {in_chat}" in sent
    assert "Needs you or in a chat" in " ".join(INSTRUCTIONS.split())

    approvals.dismiss(database, terms.id, now=NOW.timestamp())

    assert rpc.call("starters.today")["from_day"] == shown[:1]


def test_a_failed_call_keeps_nothing_and_a_read_a_minute_later_asks_again(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.fail(500, when=is_day_starters_call)
    rpc.call("starters.today")
    until(lambda: starters_asked(fake_openai))
    assert read_once_written(rpc) == {
        "from_day": [],
        "to_try": [],
        "written": False,
        "preparing": False,
        "again_in": RETRY_AFTER,
    }
    assert len(starters_asked(fake_openai)) == 1

    written(fake_openai, PREP)
    clock.now = NOW + timedelta(seconds=RETRY_AFTER)
    assert rpc.call("starters.today")["preparing"] is True
    assert read_once_written(rpc)["from_day"] == [SHOWN_PREP]
    assert len(starters_asked(fake_openai)) == 2


def test_the_call_is_recorded_and_forget_everything_clears_the_starters(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection
) -> None:
    written(fake_openai, PREP)
    assert read_once_written(rpc)["from_day"] == [SHOWN_PREP]
    assert database.execute("SELECT task FROM usage").fetchall() == [("rolodex",)]

    rpc.call("rep.forget")  # allow-word: rep - the method's name

    assert database.execute("SELECT count(*) FROM day_starters").fetchone() == (0,)


def test_starters_a_forget_overtook_while_they_were_written_are_not_kept(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection
) -> None:
    hold = Hold()
    fake_openai.reply(hold, {"from_day": [PREP], "to_try": []}, when=is_day_starters_call)
    assert rpc.call("starters.today")["preparing"] is True
    hold.wait_reached()

    rpc.call("memory.forget", {"text": "Dana"})
    hold.release()

    until(lambda: database.execute("SELECT count(*) FROM usage").fetchone() == (1,))
    assert quiet_for(
        0.5,
        lambda: database.execute(
            "SELECT 1 FROM day_starters WHERE written_at IS NOT NULL"
        ).fetchone(),
    )


def test_a_call_a_forget_overtook_keeps_nothing_and_the_call_after_it_keeps_its_own(
    rpc: Rpc, fake_openai: FakeOpenAI, database: sqlite3.Connection, clock: MovableClock
) -> None:
    before, after = Hold(), Hold()
    fake_openai.reply(before, {"from_day": [PREP], "to_try": []}, when=is_day_starters_call)
    fake_openai.reply(
        after, {"from_day": [], "to_try": [INVESTOR_UPDATE]}, when=is_day_starters_call
    )
    assert rpc.call("starters.today")["preparing"] is True
    before.wait_reached()
    rpc.call("memory.forget", {"text": "Dana"})
    clock.now = NOW + timedelta(seconds=5)
    assert rpc.call("starters.today")["preparing"] is True
    after.wait_reached()

    before.release()
    until(lambda: database.execute("SELECT count(*) FROM usage").fetchone() == (1,))
    assert quiet_for(
        0.5,
        lambda: database.execute(
            "SELECT 1 FROM day_starters WHERE written_at IS NOT NULL"
        ).fetchone(),
    )
    after.release()

    assert read_once_written(rpc)["to_try"] == [SHOWN_TRY]
    assert read_once_written(rpc)["from_day"] == []


def test_a_failed_call_a_forget_overtook_leaves_the_call_after_it_going(
    database: sqlite3.Connection,
) -> None:
    basis = store_starters.Basis("2026-11-18", "k", ())
    clean = store_starters.Starters(to_try=(store_starters.ToTry("mail", "Draft it", "Draft "),))
    first = store_starters.claim(database, now=100.0, going_for=60.0)
    store_starters.forget_all(database)
    second = store_starters.claim(database, now=105.0, going_for=60.0)
    assert first is not None and second is not None

    store_starters.release(database, first, failed_at=110.0)
    assert store_starters.claim(database, now=111.0, going_for=60.0) is None
    store_starters.keep(database, second, basis, clean, now=120.0)

    kept = store_starters.kept(database)
    assert kept is not None and (kept.starters, kept.preparing_at) == (clean, None)


@pytest.mark.parametrize(
    "app_options", [{"run_briefs": False, "own_work": {"rounds", "day_starters"}}]
)
def test_a_round_ending_prepares_the_starters(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    heartbeat_file.add("Watch for any charge over $100")
    written(fake_openai, PREP)
    fake_openai.reply("Nothing needs the user.")

    clock.now = NOW + timedelta(hours=1)

    until(lambda: starters_asked(fake_openai))
    assert rpc.call("starters.today")["preparing"] is False
