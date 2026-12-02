"""Forget everything in the store (`store.forget_everything`), with the Agent's part done the way
the store alone can: a session deleted with its files, a routine marked deleted. Every table
filled, then each checked against its fate (`store.forget_everything_tables`); the runner's
phases and what it hands the Agent; and what a few stores keep, each as the user sees it."""

import asyncio
import datetime
import json
import sqlite3
from contextlib import closing

import pytest

from atlas import paths
from atlas.store import (
    brief_notes,
    card_dismissals,
    demonstrations,
    linear_events,
    message_files,
    routine_memory,
    routines,
    secret_requests,
    takes,
)
from atlas.store import forget_everything as runner
from atlas.store import sessions as stored
from atlas.store.approvals import create_card
from atlas.store.forget_everything import Forgot, forget_everything
from atlas.store.forget_everything_tables import TABLES
from atlas.store.forgetting import (
    Forgetting,
    Forgotten,
    GoesWith,
    Kept,
    NoWords,
    Phase,
    Scrubbed,
    Sessions,
    Step,
    Thinned,
)
from atlas.store.left_out import left_out_among, left_out_people
from atlas.store.takes import Take
from tests.store import a_users_work, every_table

NOW = 1_800_000_000.0


class Deleting:
    """`Stopping` without an Agent: what each session and routine handed to it was, in order."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self.sessions: list[str] = []
        self.routines: list[str] = []

    async def forget_session(self, session_id: str) -> None:
        self.sessions.append(session_id)
        stored.delete_session(self._database, session_id)
        message_files.delete_session(self._database, session_id)

    async def delete_routine(self, routine_id: str) -> None:
        self.routines.append(routine_id)
        self._database.execute("UPDATE routines SET deleted=1 WHERE id=?", (routine_id,))


def forget(database: sqlite3.Connection, stopping: Deleting | None = None) -> Forgot:
    return asyncio.run(
        forget_everything(
            database,
            stopping or Deleting(database),
            now=NOW,
            today=datetime.date(2027, 1, 15),
            profile="default",
        )
    )


# Every row hangs from the one session, which is the user's chat.
THE_USERS_CHAT: every_table.Overrides = {
    "sessions": {"source": "chat"},
    "tasks": {"parent_id": None},
}
# Every row hangs from a session Forget everything keeps: a job's, whose task is no Wake-up's.
A_KEPT_SESSION: every_table.Overrides = {
    "sessions": {"source": "job"},
    "tasks": {"parent_id": None, "trigger": "job"},
    "meetings": {"chat_session_id": None},
    "rolodex_readings": {"task_id": None},
}


def _filled(database: sqlite3.Connection, overrides: every_table.Overrides) -> dict[str, int]:
    """Every table filled, then forgotten; how many rows each would hold had only the sessions
    Forget everything named gone (and routine memory, without which they can't)."""
    every_table.fill(database, overrides)
    with closing(sqlite3.connect(":memory:")) as alone:
        database.backup(alone)
        alone.execute("PRAGMA foreign_keys=ON")
        assert [t for t, n in every_table.counts(alone).items() if n == 0] == [], "not filled"
        stopping = Deleting(database)
        forget(database, stopping)
        # What holds a session's task goes first, as it does in Forget everything.
        before = Forgetting(alone, Deleting(alone), NOW, datetime.date(2027, 1, 15), "default")
        for step in runner.steps(Phase.BEFORE_THE_SESSIONS):
            step.run(before)
        for session_id in stopping.sessions:
            asyncio.run(before.stopping.forget_session(session_id))
        return every_table.counts(alone)


@pytest.mark.parametrize("overrides", [THE_USERS_CHAT, A_KEPT_SESSION], ids=["chat", "kept"])
def test_every_table_ends_as_its_fate_says(
    database: sqlite3.Connection, overrides: every_table.Overrides
) -> None:
    alone = _filled(database, overrides)
    after = every_table.counts(database)

    wrong = {
        table: (type(fate).__name__, alone[table], after[table])
        for table, fate in TABLES.items()
        if table in after
        and not (
            (isinstance(fate, Forgotten) and after[table] == 0)
            or (isinstance(fate, Thinned | GoesWith) and after[table] <= alone[table])
            or (isinstance(fate, Scrubbed | Kept | NoWords) and after[table] == alone[table])
        )
    }

    assert wrong == {}, "table: (fate, rows had only the sessions gone, rows after)"


def test_what_goes_with_the_users_chat_goes(database: sqlite3.Connection) -> None:
    _filled(database, THE_USERS_CHAT)
    after = every_table.counts(database)

    assert {
        table: after[table]
        for table, fate in TABLES.items()
        if fate == GoesWith("sessions") and after[table]
    } == {}


def test_other_work_runs_between_the_sessions_it_forgets(database: sqlite3.Connection) -> None:
    # ESO-213: 30,000 chats held the engine for 200 s, so the window heard no answer to its
    # heartbeat for 60 s and gave up on Forget everything while it went on.
    for number in range(3):
        stored.create_session(database, f"chat-{number}", source="chat", model="m", now=NOW)
    stopping = Deleting(database)
    gone_when_others_ran: list[int] = []

    async def forget_beside_other_work() -> None:
        async def other_work() -> None:
            while True:
                gone_when_others_ran.append(len(stopping.sessions))
                await asyncio.sleep(0)

        others = asyncio.create_task(other_work())
        await forget_everything(
            database, stopping, now=NOW, today=datetime.date(2027, 1, 15), profile="default"
        )
        others.cancel()

    asyncio.run(forget_beside_other_work())

    assert {1, 2} <= set(gone_when_others_ran)


def test_the_phases_run_in_order_and_the_sessions_are_read_before_any_goes(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    def step(name: str, phase: Phase) -> Step:
        return Step(name, phase, lambda _: ran.append(name))

    async def later(forgetting: Forgetting) -> None:
        ran.append("research")
        await forgetting.stopping.forget_session("research-1")

    monkeypatch.setattr(
        runner,
        "DECLARED",
        (
            step("Traces", Phase.AFTER_EVERY_RUN),
            Step("research", Phase.LAST_OF_THE_WORDS, later),
            step("notes", Phase.AFTER_THE_SESSIONS),
            Sessions("chats", lambda _: ran.append("read chats") or ["chat-1", "chat-2"], True),
            step("routine memory", Phase.BEFORE_THE_SESSIONS),
            Sessions("Wake-ups", lambda _: ran.append("read Wake-ups") or ["woke-1"]),
            step("Rolodex", Phase.AFTER_THE_SESSIONS),
        ),
    )
    stopping = Deleting(database)

    forgot = forget(database, stopping)

    assert (ran, stopping.sessions, forgot) == (
        ["routine memory", "read chats", "read Wake-ups", "notes", "Rolodex", "research", "Traces"],
        ["chat-1", "chat-2", "woke-1", "research-1"],
        Forgot(sessions=2, kept_left_out=0),
    )


def _held(database: sqlite3.Connection, ids: dict[str, str]) -> dict[str, object]:
    uploads = paths.rolodex_uploads_dir()
    memory = routine_memory.read(database, ids["routine"])
    check = routines.find(database, ids["check"])
    return {
        "forgotten tables still holding rows": {
            table: rows
            for table, rows in every_table.counts(database).items()
            if isinstance(TABLES[table], Forgotten) and rows
        },
        "Open item check deleted": check is not None and check.deleted,
        "routine memory": [memory[key] for key in ("previous_result", "last_success_at")]
        + [memory["progress"]],
        "files handed in": sorted(p.name for p in uploads.iterdir()) if uploads.exists() else [],
        "left out": [
            address for address, _ in left_out_among(["ana@globex.com", "tom@fabrikam.com"])
        ],
        "left out of campaigns": [p.email for p in left_out_people(database)],
        "brief switch": brief_notes.meetings(database, "pre"),
        "write-up's promise": database.execute(
            "SELECT task, commitment_id FROM meeting_promises"
        ).fetchall(),
    }


def test_forget_everything_keeps_who_is_left_out_the_brief_switch_and_the_write_up(
    database: sqlite3.Connection,
) -> None:
    ids = a_users_work.fill(database)
    stopping = Deleting(database)

    forgot = forget(database, stopping)
    once = _held(database, ids)

    assert forgot.kept_left_out == 2
    assert (stopping.routines, ids["reading"] in stopping.sessions) == ([ids["check"]], True)
    assert once == {
        "forgotten tables still holding rows": {},
        "Open item check deleted": True,
        "routine memory": ["", None, {}],
        "files handed in": [],
        "left out": ["ana@globex.com", "tom@fabrikam.com"],
        "left out of campaigns": ["lee@initech.com", "ana@globex.com", "tom@fabrikam.com"],
        "brief switch": "external",
        "write-up's promise": [("Send the pricing", None)],
    }
    again = Deleting(database)
    assert forget(database, again) == Forgot(sessions=0, kept_left_out=2)
    assert (again.routines, _held(database, ids)) == ([], once)


def test_forget_everything_forgets_what_the_user_dictated(database: sqlite3.Connection) -> None:
    said = datetime.datetime(2027, 1, 15, 9, tzinfo=datetime.UTC)
    takes.save(database, Take("take-1", said, "Mail", "Tell Priya it's 40k", "pasted", 2100, 80))

    forget(database)

    assert takes.recent(database) == []


def test_forget_everything_deletes_the_logs_and_crash_reports_the_users_desktops_sent(
    database: sqlite3.Connection,
) -> None:
    # Window errors in a sent log can quote what the user typed; a crash report, what was on screen.
    for folder, name in (
        (paths.desktop_logs_dir(), "20261116T090000000000Z-1a2b3c4d-0.1.6.log.gz"),
        (paths.desktop_crashes_dir(), "20261116T090000000000Z-1a2b3c4d-0.1.6.dmp"),
    ):
        folder.mkdir(parents=True)
        (folder / name).write_bytes(b"Tell Priya it's 40k")

    forget(database)

    assert [
        sorted(p.name for p in folder.iterdir()) if folder.exists() else []
        for folder in (paths.desktop_logs_dir(), paths.desktop_crashes_dir())
    ] == [[], []]
    forget(database)


def _session(database: sqlite3.Connection, session_id: str, source: stored.Source) -> str:
    stored.create_session(database, session_id, source=source, model="gpt-6-luna", now=NOW)
    return session_id


def _asked_in(database: sqlite3.Connection, session_id: str) -> str:
    """A secret, a demonstration and a dismissed card, each asked for in `session_id`."""
    secret_requests.ask(
        database,
        session_id=session_id,
        tool_call_id=f"call-{session_id}",
        task_id=None,
        name="HUBSPOT_TOKEN",
        label="HubSpot token for Priya's account",
        description="To read Priya's deals",
        now=NOW,
    )
    demonstrations.create(
        database,
        id=f"demo-{session_id}",
        session_id=session_id,
        task_id=f"task-{session_id}",
        epoch=1,
        goal="File Priya's expenses in Navan",
        state="recording",
        started_at=NOW,
        deadline=NOW + 600,
        detail="Watching Priya's screen",
    )
    card = create_card(
        database,
        session_id=session_id,
        tool_call_id=f"call-{session_id}",
        connection_id=None,
        account="dana@northwind.io",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Pricing"},
        summary="Email to Priya",
        now=NOW,
    )
    card_dismissals.record(database, card.id, "approval", "Send Priya the pricing", now=NOW)
    return card.id


def _left(database: sqlite3.Connection, table: str) -> list[str]:
    return [row[0] for row in database.execute(f"SELECT session_id FROM {table}")]


def test_nothing_a_forgotten_session_asked_for_stays_behind_it(
    database: sqlite3.Connection,
) -> None:
    _asked_in(database, _session(database, "chat-1", "chat"))
    kept = _asked_in(database, _session(database, "run-1", "job"))

    forget(database)

    assert {
        "secret requests": _left(database, "secret_requests"),
        # Each keeps its id, state and task, so its recording on the cloud computer still goes.
        "demonstrations": database.execute(
            "SELECT session_id,goal,detail,evidence FROM demonstrations ORDER BY session_id"
        ).fetchall(),
        "dismissed cards": [
            row[0] for row in database.execute("SELECT card_id FROM card_dismissals")
        ],
    } == {
        "secret requests": ["run-1"],
        "demonstrations": [
            ("chat-1", "", None, "{}"),
            ("run-1", "File Priya's expenses in Navan", "Watching Priya's screen", "{}"),
        ],
        "dismissed cards": [kept],
    }


def test_forget_everything_empties_the_retired_table_of_routine_proposals(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO routine_proposals (id, session_id, definition, state, created_at)"
        " VALUES ('p-1', 'gone', ?, 'pending', ?)",
        ('{"instruction": "Each Monday, tell me who at Acme went quiet"}', NOW),
    )

    forget(database)

    assert database.execute("SELECT count(*) FROM routine_proposals").fetchone() == (0,)


def _delivered(database: sqlite3.Connection, delivery: str) -> bool:
    said = {"type": "Comment", "data": {"body": f"Priya wants the pilot moved to May ({delivery})"}}
    return linear_events.receive(
        database, "linear", "c-linear", "", 1, delivery, f"hash-{delivery}", json.dumps(said), NOW
    )


def test_a_handled_linear_delivery_keeps_no_copy_of_what_it_said(
    database: sqlite3.Connection,
) -> None:
    _delivered(database, "d-1")
    _delivered(database, "d-2")
    (done,) = database.execute("SELECT id FROM linear_event_receipts WHERE delivery_id='d-1'")
    linear_events.handled(database, done[0])

    forget(database)

    assert database.execute(
        "SELECT delivery_id,payload_hash,payload LIKE '%Priya%' FROM linear_event_receipts"
        " ORDER BY delivery_id"
    ).fetchall() == [("d-1", "hash-d-1", 0), ("d-2", "hash-d-2", 1)]
    assert not _delivered(database, "d-1"), "a replay is still refused"
