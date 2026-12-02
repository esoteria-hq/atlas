"""`atlas forget-everything [--next-tester]`, run with the profile's engine and worker stopped
(`profilectl reset`): the Forget everything the app's button runs, and with `--next-tester` Atlas's
own past work and every brief and file it made too, so Home, Needs you, What Atlas did and
Documents show nothing of it, after which brief delivery writes today's brief and an upcoming
meeting's brief afresh, never a stuck one for what was deleted, and the user's routines run
again. It refuses while the engine runs, and running it again ends the same."""

import asyncio
import sqlite3
import threading
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import cli, config
from atlas.api.app import create_app
from atlas.api.forget_command import EngineRunning, run
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.proactive.jobs import Counts, JobKind
from atlas.proactive.worker import Worker
from atlas.store import (
    calendar_creates,
    canvases,
    db,
    docs,
    saved_drafts,
    sessions,
    tasks,
)
from atlas.store.db import connect, transaction
from tests.api.document_records import canvas, published, routine, run_of, work
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import brief_passes
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.waits import until

WINGTIP = "Wingtip is hiring 40 sales reps"  # allow-word: reps - a live Finding's words
# 06:01 in Kolkata: a minute into the morning brief's window.
MORNING = datetime(2026, 10, 10, 0, 31, tzinfo=UTC)
MEETING = Event(
    "acme", "Acme renewal", MORNING + timedelta(minutes=40), MORNING + timedelta(hours=1)
)


class Engine:
    """The profile's engine on the test's fakes, started and stopped as its units are; each run
    has clients of its own, as each process closes its own when it stops."""

    def __init__(
        self, fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
    ) -> None:
        self._fake_openai = fake_openai
        self._fake_google = fake_google
        self._clock = clock

    @contextmanager
    def running(self) -> Generator[tuple[Rpc, TestClient]]:
        app = create_app(
            openai=self._fake_openai.client(),
            clock=self._clock,
            providers=Providers(self._fake_google.provider()),
            run_briefs=True,
            restart_within=0,
        )
        with (
            rep_client(app) as client,
            browser_beside(client) as browser,
            client.websocket_connect("/ws") as socket,
        ):
            yield Rpc(socket), browser


@pytest.fixture
def engine(fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock) -> Engine:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.play(lambda body: ("Words from before the reset.",))
    clock.now = MORNING - timedelta(minutes=15)
    return Engine(fake_openai, fake_google, clock)


def briefs_written() -> dict[str, str]:
    """Each brief written so far, by its kind: its id."""
    with closing(connect()) as database:
        rows = database.execute("SELECT kind, id FROM briefs WHERE body<>''").fetchall()
    return {kind: identity for kind, identity in rows}


def try_again_cards() -> list[str]:
    """The tasks waiting on the user's Try again: a brief Atlas couldn't write."""
    with closing(connect()) as database:
        rows = database.execute("SELECT id FROM tasks WHERE wait_reason='try-again'").fetchall()
    return [identity for (identity,) in rows]


def a_week_of_work(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> str:
    """A chat, a routine's run, the morning brief Atlas waited for and a meeting's brief, the
    files Atlas made (a chat's report, a Canvas, a Doc and a routine's report, which the user
    opened), and Atlas's own past work (`atlas_s_own_past_work`); the id of the routine it ran."""
    connect_google(rpc, browser, fake_google, "jordan@example.com")
    fake_google.calendar("jordan@example.com").add(MEETING)
    until(morning_slots_awaited)
    clock.now = MORNING
    chat = rpc.call("session.create")["session_id"]
    rpc.submit(chat, "What's on today?")
    until(lambda: set(briefs_written()) == {"morning", "pre"})
    asked = work("chat", "Pipeline review", MORNING)
    published(asked, "Pipeline.md", MORNING, "# Pipeline\nAcme renews.")
    canvas(asked, "Pipeline board", MORNING)
    weekly = run_of(routine("Weekly pipeline", MORNING), MORNING)
    report = published(weekly, "Weekly.md", MORNING, "# Week\nAcme renews.")
    with closing(connect()) as database:
        doc = docs.new(database, "Acme plan", MORNING.timestamp())
        doc_file = published(asked, "Acme plan.doc.md", MORNING, "Acme renews.")
        docs.save(
            database, doc, body="Acme renews.", by="atlas", after=0, now=MORNING.timestamp(),
            file_id=doc_file,
        )  # fmt: skip
    rpc.call("document.get", {"id": report})
    return atlas_s_own_past_work(MORNING)


def atlas_s_own_past_work(at: datetime) -> str:
    """A Finding from Atlas's own check (Home's Today's output), a run of the user's routine with
    its card, one of its runs that expired with Atlas's finished work, an email draft Atlas saved
    and an invite it sent (What Atlas did); the routine's id."""
    now = at.timestamp()
    friday = routine("Friday report", at)
    # One transaction: a task the engine saw half written would be taken up as new work.
    with closing(connect()) as database, transaction(database):
        check = begun(database, "event", "Look into Wingtip", now)
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,category,category_reason) "
            "VALUES(?,NULL,?,?,'check','wingtip',1,?,'answer','')",
            (check.id, WINGTIP, now, "Wingtip posted 40 sales roles this week."),
        )
        tasks.finish(database, check, "completed", now=now, result="Published the card.")
        ran = begun(database, "job", "Friday report", now)
        database.execute(
            "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)", (friday, ran.id, now, "scheduled:1")
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,communication) "
            "VALUES(?,?,?,?,?)",
            (ran.id, friday, "Friday report sent", now, "Sent the Friday report."),
        )
        tasks.finish(database, ran, "completed", now=now, result="Sent it.")
        database.execute(
            "INSERT INTO expired_routine_runs VALUES (?,?,'completed',?,'Sent it.')",
            (uuid.uuid4().hex, friday, now - 40 * 86400),
        )
        saved_drafts.keep(
            database, session_id=check.session_id, account="jordan@example.com",
            recipients=["rosa@wingtip.com"], subject="Wingtip's new team", now=now,
        )  # fmt: skip
        invite = '{"title": "Wingtip intro", "attendees": ["rosa@wingtip.com"]}'
        calendar_creates.begin(database, "invite", "connection", invite)
        calendar_creates.created(database, "invite", "event", now=now)
    return friday


def begun(database: Any, source: sessions.Source, title: str, now: float) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source=source, model="gpt", now=now)
    sessions.set_title(database, session, title, source="rep")
    message = sessions.add_message(database, session, sessions.Message("user", title), now=now)
    return tasks.begin(
        database, session_id=session, message_id=message, instruction=title, trigger=source,
        toolset="proactive", owner="atlas", now=now,
    )  # fmt: skip


def what_the_user_sees(rpc: Rpc) -> dict[str, dict[str, str]]:
    """The cards on Home and Needs you, What Atlas did and Documents, each by id: its words."""
    return {
        "cards": {card["id"]: card["title"] for card in rpc.call("execution.list")["cards"]},
        "what Atlas did": {
            record["id"]: record["text"]
            for record in rpc.call("trail.list", {"limit": 200})["records"]
        },
        "documents": {
            document["id"]: document["title"] for document in rpc.call("document.list")["documents"]
        },
    }


def morning_slots_awaited() -> int:
    with closing(connect()) as database:
        return database.execute("SELECT count(*) FROM brief_slots").fetchone()[0]


def what_is_left() -> dict[str, Any]:
    with closing(connect()) as database:
        return {
            "chats": len(sessions.the_reps_sessions(database)),
            "sessions": database.execute("SELECT count(*) FROM sessions").fetchone()[0],
            "briefs": database.execute("SELECT count(*) FROM briefs").fetchone()[0],
            "files": database.execute("SELECT count(*) FROM published_files").fetchone()[0],
            "morning slots": morning_slots_awaited(),
            "routine runs": database.execute("SELECT count(*) FROM routine_runs").fetchone()[0],
            "docs": docs.listed(database),
            "canvases": canvases.listed(database),
            "reads": database.execute("SELECT count(*) FROM document_reads").fetchone()[0],
            "routines": sorted(
                name for (name,) in database.execute("SELECT name FROM routines WHERE deleted=0")
            ),
        }


def every_tables_rows() -> dict[str, int]:
    with closing(connect()) as database:
        names = [
            name
            for (name,) in database.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND sql NOT LIKE 'CREATE VIRTUAL TABLE%'"
            )
        ]
        return {n: database.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def test_for_the_next_tester_documents_go_and_todays_and_a_meetings_briefs_are_written_afresh(
    engine: Engine, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    with engine.running() as (rpc, browser):
        a_week_of_work(rpc, browser, fake_google, clock)
        before = briefs_written()

    reset = asyncio.run(run(next_tester=True, clock=clock))

    assert (reset.before.chats, reset.before.briefs) == (2, 2)
    assert reset.before.files >= 4
    assert (reset.after.chats, reset.after.briefs, reset.after.files) == (0, 0, 0)
    assert what_is_left() == {
        "chats": 0,
        "sessions": 0,
        "briefs": 0,
        "files": 0,
        "morning slots": 0,
        "routine runs": 0,
        "docs": [],
        "canvases": [],
        "reads": 0,
        "routines": [
            "Friday report",
            "Morning brief",
            "Post-meeting brief",
            "Pre-meeting brief",
            "Weekly pipeline",
        ],
    }
    with engine.running() as (rpc, _):
        fresh = until(lambda: (found := briefs_written()).keys() == {"morning", "pre"} and found)
        assert set(fresh.values()).isdisjoint(before.values())
        assert try_again_cards() == []


def test_for_the_next_tester_nothing_is_left_of_atlas_s_past_work_and_the_users_routine_runs_again(
    engine: Engine, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    with engine.running() as (rpc, browser):
        friday = a_week_of_work(rpc, browser, fake_google, clock)
        before = what_the_user_sees(rpc)
    assert WINGTIP in before["cards"].values()
    assert {
        WINGTIP,
        "Friday report sent",
        "Friday report",
        "Saved a draft to rosa@wingtip.com: Wingtip's new team",
        "Invited rosa@wingtip.com to “Wingtip intro”",
    } <= set(before["what Atlas did"].values())

    asyncio.run(run(next_tester=True, clock=clock))

    with engine.running() as (rpc, _):
        after = what_the_user_sees(rpc)
        assert rpc.call("routine.run", {"routine_id": friday})["status"] == "started"
    for place, seen in before.items():
        assert {each: seen[each] for each in seen.keys() & after[place].keys()} == {}, place


def test_todays_morning_brief_gone_after_its_window_is_never_a_stuck_missed_one(
    engine: Engine,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with engine.running() as (rpc, browser):
        a_week_of_work(rpc, browser, fake_google, clock)

    asyncio.run(run(next_tester=True, clock=clock))
    clock.now = MORNING + timedelta(hours=3)

    passes = brief_passes(monkeypatch, "morning")
    with engine.running():
        passes.wait()
        assert try_again_cards() == []
        assert briefs_written() == {}


def test_running_it_again_ends_the_same(
    engine: Engine, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    with engine.running() as (rpc, browser):
        a_week_of_work(rpc, browser, fake_google, clock)
    asyncio.run(run(next_tester=True, clock=clock))
    once = every_tables_rows()

    again = asyncio.run(run(next_tester=True, clock=clock))

    assert again.before == again.after
    assert every_tables_rows() == once


def test_without_next_tester_briefs_and_files_stay(
    engine: Engine, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    with engine.running() as (rpc, browser):
        a_week_of_work(rpc, browser, fake_google, clock)

    reset = asyncio.run(run(next_tester=False, clock=clock))

    assert reset.after.chats == 0
    assert (reset.after.briefs, reset.after.files) == (reset.before.briefs, reset.before.files)


def test_it_refuses_while_the_engine_runs_and_changes_nothing(
    engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    with engine.running() as (rpc, _):
        chat = rpc.call("session.create")["session_id"]
        rpc.submit(chat, "What's on today?")

        with pytest.raises(EngineRunning):
            asyncio.run(run(next_tester=True))
        with pytest.raises(SystemExit) as refused:
            cli.main(["forget-everything", "--next-tester"])

        assert refused.value.code != 0
        assert "stop" in str(refused.value.code) or "stop" in capsys.readouterr().err
        assert [s["id"] for s in rpc.call("session.list")["sessions"]] == [chat]


def test_a_worker_started_once_it_found_none_running_claims_no_job_until_it_ends(
    clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[str] = []

    async def reading(_: Using) -> Counts:
        read.append("rolodex")
        return {}

    def a_worker_looks() -> None:
        kinds = {"rolodex.read": JobKind(reading, longest_run=timedelta(hours=2))}
        with closing(connect()) as database:
            asyncio.run(Worker(database, Providers(), clock, kinds=kinds).look())

    found_stopped = db.leave_wal
    while_it_ran: list[list[str]] = []

    def a_worker_starts_after_the_check(connection: sqlite3.Connection) -> bool:
        stopped = found_stopped(connection)
        starting = threading.Thread(target=a_worker_looks)
        starting.start()
        starting.join()
        while_it_ran.append(list(read))
        return stopped

    monkeypatch.setattr(db, "leave_wal", a_worker_starts_after_the_check)

    asyncio.run(run(next_tester=True, clock=clock))
    a_worker_looks()

    assert while_it_ran == [[]]
    assert read == ["rolodex"]
