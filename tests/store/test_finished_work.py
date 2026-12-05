"""Which of Atlas's own finished work is expired: what Atlas started itself and finished more than
30 days ago, unless something still shown or still at work reads it."""

import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing

import pytest

from atlas.store import finished_work, tasks
from atlas.store.db import connect
from atlas.store.routines import HISTORY_RUNS
from atlas.store.sessions import Message, Source, add_message, create_session

DAY = 86400.0
NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def work(
    database: sqlite3.Connection,
    *,
    ended_days_ago: float,
    source: Source = "event",
    toolset: str = "wake_up",
    status: tasks.TaskStatus = "completed",
    parent_id: str | None = None,
) -> tuple[str, str]:
    """A session of `source` with one task that ended `ended_days_ago`; (session, task)."""
    at = NOW - ended_days_ago * DAY
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source=source, model="gpt-6-luna", now=at)
    message_id = add_message(database, session_id, Message("user", "A new email came"), now=at)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Look into the new email",
        trigger=source,
        toolset=toolset,
        owner="test",
        now=at,
        parent_id=parent_id,
    )
    database.execute("UPDATE tasks SET status=? WHERE id=?", (status, task.id))
    return session_id, task.id


def expired(database: sqlite3.Connection) -> list[str]:
    return finished_work.expired(database, now=NOW, limit=100)


def test_atlas_own_work_that_ended_over_30_days_ago_is_expired(
    database: sqlite3.Connection,
) -> None:
    old, _ = work(database, ended_days_ago=31)
    round_, _ = work(database, ended_days_ago=40, source="round", toolset="round")
    job, _ = work(database, ended_days_ago=45, source="job", toolset="financial")
    work(database, ended_days_ago=29)

    assert expired(database) == [job, round_, old]


@pytest.mark.parametrize("source", ["chat", "compose"])
def test_the_users_own_chats_never_expire(database: sqlite3.Connection, source: Source) -> None:
    work(database, ended_days_ago=400, source=source, toolset="chat")

    assert expired(database) == []


@pytest.mark.parametrize("status", ["ready", "running", "waiting"])
def test_work_not_finished_never_expires(
    database: sqlite3.Connection, status: tasks.TaskStatus
) -> None:
    work(database, ended_days_ago=60, status=status)

    assert expired(database) == []


def test_a_subagents_session_goes_with_its_root_and_keeps_it_while_at_work(
    database: sqlite3.Connection,
) -> None:
    root, root_task = work(database, ended_days_ago=60)
    work(database, ended_days_ago=60, source="job", toolset="subagent", parent_id=root_task)
    assert expired(database) == [root]

    work(
        database,
        ended_days_ago=60,
        source="job",
        toolset="subagent",
        parent_id=root_task,
        status="running",
    )
    assert expired(database) == []


def test_a_subagent_of_the_users_chat_never_expires(database: sqlite3.Connection) -> None:
    _, chat_task = work(database, ended_days_ago=60, source="chat", toolset="chat")
    work(database, ended_days_ago=60, source="job", toolset="subagent", parent_id=chat_task)

    assert expired(database) == []


def test_a_subagent_still_touched_lately_keeps_its_root(database: sqlite3.Connection) -> None:
    _, root_task = work(database, ended_days_ago=60)
    work(database, ended_days_ago=3, source="job", toolset="subagent", parent_id=root_task)

    assert expired(database) == []


type Keeper = Callable[[sqlite3.Connection, str, str], None]


def _card(status: str) -> Keeper:
    def card(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, account, kind, payload,"
            " summary, status, created_at) VALUES (?, ?, 'call-1', 'dana@acme.com',"
            " 'email.send', '{}', 'Email to priya@acme.com', ?, ?)",
            (uuid.uuid4().hex, session_id, status, NOW - 60 * DAY),
        )

    return card


def _atlas_card(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    database.execute(
        "INSERT INTO execution_cards (task_id, title, scheduled_at, origin_kind, visible)"
        " VALUES (?, 'Acme replied', ?, 'event', 1)",
        (task_id, NOW - 60 * DAY),
    )


def _brief(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    database.execute(
        "INSERT INTO briefs (id, kind, occurrence, for_date, title, created_at, task_id, skill_id,"
        " skill_version, body) VALUES (?, 'morning', '2026-10-01', '2026-10-01', 'Your morning',"
        " ?, ?, 'morning-brief', 1, 'Three meetings today')",
        (uuid.uuid4().hex, NOW - 60 * DAY, task_id),
    )


def _undecided_report(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    database.execute(
        "INSERT INTO coordinator_reports (task_id, status, reported_at) VALUES (?, 'done', ?)",
        (task_id, NOW - 60 * DAY),
    )


def _published_file(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    database.execute(
        "INSERT INTO published_files (id, task_id, session_id, name, kind, media_type, size,"
        " digest, created_at) VALUES (?, ?, ?, 'acme.md', 'markdown', 'text/markdown', 10,"
        " 'digest', ?)",
        (uuid.uuid4().hex, task_id, session_id, NOW - 60 * DAY),
    )


@pytest.mark.parametrize(
    "keeps",
    [
        pytest.param(_card("pending"), id="a card waiting on Needs you"),
        pytest.param(_card("sent"), id="a card on the Trail"),
        pytest.param(_atlas_card, id="an Atlas card or Result"),
        pytest.param(_brief, id="a brief in Documents"),
        pytest.param(_published_file, id="a file in Documents"),
        pytest.param(_undecided_report, id="a report the Coordinator owes"),
    ],
)
def test_work_something_still_shown_reads_never_expires(
    database: sqlite3.Connection, keeps: Keeper
) -> None:
    session_id, task_id = work(database, ended_days_ago=60)
    keeps(database, session_id, task_id)

    assert expired(database) == []


def _hidden_atlas_card(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    database.execute(
        "INSERT INTO execution_cards (task_id, title, scheduled_at, origin_kind, visible)"
        " VALUES (?, 'Your Mac is connected', ?, 'connection', 0)",
        (task_id, NOW - 60 * DAY),
    )


def _once_shown_atlas_card(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    _hidden_atlas_card(database, session_id, task_id)
    database.execute("UPDATE execution_cards SET shown_at = ? WHERE task_id = ?", (NOW, task_id))


def _notification(delivered: bool, days_ago: float = 60) -> Keeper:
    def notification(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
        database.execute(
            "INSERT INTO task_notifications (task_id, session_id, kind, heading, created_at,"
            " delivered) VALUES (?, ?, 'stuck', 'Atlas has one piece of work paused', ?, ?)",
            (task_id, session_id, NOW - days_ago * DAY, int(delivered)),
        )

    return notification


def _listed_dismissal(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
    _card("dismissed")(database, session_id, task_id)
    (card_id,) = database.execute(
        "SELECT id FROM approvals WHERE session_id = ?", (session_id,)
    ).fetchone()
    database.execute(
        "INSERT INTO card_dismissals (card_id, card, heading, dismissed_at)"
        " VALUES (?, 'approval', 'Email to Priya', ?)",
        (card_id, NOW - 60 * DAY),
    )


def _connect_card(settled: bool) -> Keeper:
    def card(database: sqlite3.Connection, session_id: str, task_id: str) -> None:
        database.execute(
            "INSERT INTO connect_cards (id, session_id, tool_call_id, connector, why, asked_at,"
            " settled_at, task_id) VALUES (?, ?, 'call-1', 'hubspot', 'To read the deal', ?, ?, ?)",
            (
                uuid.uuid4().hex,
                session_id,
                NOW - 60 * DAY,
                NOW - 59 * DAY if settled else None,
                task_id,
            ),
        )

    return card


@pytest.mark.parametrize(
    ("row", "keeps"),
    [
        pytest.param(_hidden_atlas_card, False, id="an Atlas card never shown"),
        pytest.param(_once_shown_atlas_card, True, id="an Atlas card shown once, set aside since"),
        pytest.param(_notification(delivered=True), False, id="a notice delivered"),
        pytest.param(_notification(delivered=False), False, id="a notice past its 30 days"),
        pytest.param(_notification(delivered=False, days_ago=2), True, id="a notice on its way"),
        pytest.param(_card("dismissed"), False, id="a draft Atlas dismissed, listed nowhere"),
        pytest.param(_listed_dismissal, True, id="a card the Trail can bring back"),
        pytest.param(_connect_card(settled=True), False, id="a connect card settled"),
        pytest.param(_connect_card(settled=False), True, id="a connect card waiting"),
    ],
)
def test_a_row_keeps_work_only_while_the_user_can_see_or_act_on_it(
    database: sqlite3.Connection, row: Keeper, keeps: bool
) -> None:
    session_id, task_id = work(database, ended_days_ago=60)
    row(database, session_id, task_id)

    assert expired(database) == ([] if keeps else [session_id])


def _routine(database: sqlite3.Connection) -> str:
    routine_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO routines (id, name, instruction, timezone, created_at)"
        " VALUES (?, 'Mail watch', 'Tell me about new mail', 'UTC', ?)",
        (routine_id, NOW - 400 * DAY),
    )
    return routine_id


def test_a_routines_quiet_runs_past_its_history_expire_and_its_history_stays(
    database: sqlite3.Connection,
) -> None:
    routine_id = _routine(database)
    sessions: list[str] = []
    for number in range(HISTORY_RUNS + 2):
        days_ago = 100 - number
        session_id, task_id = work(
            database, ended_days_ago=days_ago, source="job", toolset="routine"
        )
        database.execute(
            "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence)"
            " VALUES (?, ?, ?, ?)",
            (routine_id, task_id, NOW - days_ago * DAY, f"occurrence-{number}"),
        )
        sessions.append(session_id)

    assert sorted(expired(database)) == sorted(sessions[:2])


def test_what_a_subagents_work_left_keeps_its_root(database: sqlite3.Connection) -> None:
    _, root_task = work(database, ended_days_ago=60)
    child_session, child_task = work(
        database, ended_days_ago=60, source="job", toolset="subagent", parent_id=root_task
    )
    _atlas_card(database, child_session, child_task)

    assert expired(database) == []


def test_a_decided_report_lets_the_work_go(database: sqlite3.Connection) -> None:
    session_id, task_id = work(database, ended_days_ago=60)
    _undecided_report(database, session_id, task_id)
    database.execute("UPDATE coordinator_reports SET decision='drop', decided_at=? ", (NOW,))

    assert expired(database) == [session_id]


def test_the_oldest_go_first_at_most_the_limit(database: sqlite3.Connection) -> None:
    newest, _ = work(database, ended_days_ago=31)
    oldest, _ = work(database, ended_days_ago=90)
    work(database, ended_days_ago=60)

    assert finished_work.expired(database, now=NOW, limit=1) == [oldest]
    assert newest not in finished_work.expired(database, now=NOW, limit=2)


def test_every_column_naming_a_session_task_or_run_is_decided(
    database: sqlite3.Connection,
) -> None:
    """A table that names a session, task or run says whether it keeps Atlas's finished work or
    goes with it (or copes without it), so a new one can't make old work vanish from under it."""
    named: set[str] = set()
    tables = [
        row[0]
        for row in database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE '%!_fts%' ESCAPE '!'"
        )
    ]
    for table in tables:
        pointing = {
            fk[3]
            for fk in database.execute(f'PRAGMA foreign_key_list("{table}")')
            if fk[2] in ("sessions", "tasks", "runs")
        }
        for column in database.execute(f'PRAGMA table_info("{table}")'):
            name = column[1]
            if name in pointing or name.endswith(("session_id", "task_id", "run_id")):
                named.add(f"{table}.{name}")

    keeps = {f"{holder.table}.{holder.column}" for holder in finished_work.KEEPS_IT}
    declared = keeps | finished_work.GOES_WITH_IT
    assert keeps.isdisjoint(finished_work.GOES_WITH_IT), (
        f"{keeps & finished_work.GOES_WITH_IT} both keep the work and go with it: take each out "
        "of one of KEEPS_IT and GOES_WITH_IT in atlas/store/finished_work.py"
    )
    assert named <= declared, (
        f"{sorted(named - declared)} name a session, task or run and aren't declared: add each "
        "to atlas/store/finished_work.py, to KEEPS_IT when a row there keeps the work it names "
        "(say why), else to GOES_WITH_IT"
    )
    assert declared <= named, (
        f"{sorted(declared - named)} are no column now: take them out of "
        "atlas/store/finished_work.py"
    )
