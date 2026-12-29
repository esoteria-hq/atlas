"""Over random accounts, trail.list placing its older records answers just as it does wording
every record. Each case is made from its seed alone, so a failing one runs again by its number."""

import json
import multiprocessing
import shutil
import sqlite3
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, date, datetime, timedelta, tzinfo
from random import Random
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas import paths
from atlas.api.contracts.trail import TrailListParams, TrailListResult
from atlas.api.trail_handlers import trail_answers
from atlas.store import month_worth, rolodex_history, rolodex_pages, trail_kept
from atlas.store.db import connect
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.trail import Entry, Placed
from atlas.store.trail_rolodex import page_updates
from tests.waits import HANG_GUARD

DAY = 86400.0
ZONES = (
    "UTC",
    "America/New_York",
    "Europe/London",
    "Asia/Kolkata",
    "Pacific/Chatham",
    "Pacific/Kiritimati",
)
# Clock changes in New York, London and Chatham, a month's and a year's first day, a plain one.
DAYS = (
    date(2026, 3, 8),
    date(2026, 11, 1),
    date(2026, 3, 29),
    date(2026, 10, 25),
    date(2026, 4, 5),
    date(2026, 9, 27),
    date(2027, 1, 1),
    date(2026, 12, 16),
)
EMAIL = json.dumps(
    {"to": ["Bob <P1@acme.com>"], "cc": [], "bcc": [], "subject": "Terms", "body": "Hi"}
)
CALENDAR = json.dumps(
    {"action": "create", "title": "Review", "start": "9", "end": "10", "attendees": ["p2@acme.com"]}
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        # An old account can hold rows whose task, session or routine is long gone.
        database.execute("PRAGMA foreign_keys=OFF")
        yield database


def row(database: sqlite3.Connection, table: str, **values: Any) -> None:
    database.execute(
        f"INSERT INTO {table}({','.join(values)}) VALUES ({','.join('?' * len(values))})",
        list(values.values()),
    )


def account(database: sqlite3.Connection, random: Random) -> float:
    """A random account of every age, with rows that name nothing and times that tie or sit on the
    edge of the day, the month and the week Home shows; the time it is read at."""
    zone = random.choice(ZONES)
    paths.config_file().write_text(f"timezone: {zone}\n")
    midnight = datetime.combine(random.choice(DAYS), datetime.min.time(), ZoneInfo(zone))
    now = midnight.timestamp() + random.choice((0.0, 1.0, -1.0, random.uniform(-3, 27) * 3600))
    month = month_worth.month_of(None, now=now, zone=ZoneInfo(zone))
    edges = [month.start, month.end, midnight.timestamp(), now, now - 7 * DAY]
    edges += [(midnight - timedelta(days=days)).timestamp() for days in (1, 2)]

    def at() -> float:
        if random.random() < 0.3:
            return random.choice(edges) + random.choice((0.0, 0.0, 1.0, -1.0))
        old = random.choice((1, 8, 40, 400, 4000)) * DAY * random.random()
        return now - (old if random.random() < 0.6 else old // 3600 * 3600)

    sessions, routines = homes(database, random, now)
    tasks = work(database, random, now, at, sessions, routines)
    cards(database, random, now, at, sessions, tasks)
    database.commit()
    memory(random, at, sessions)
    return now


def homes(database: sqlite3.Connection, random: Random, now: float) -> tuple[list[str], list[str]]:
    sessions = [f"s{n}" for n in range(random.randint(1, 8))]
    routines = [f"r{n}" for n in range(3)] + ["brief:morning"]
    for each in sessions:
        source = random.choice(("chat", "compose", "job", "event", "round"))
        row(
            database,
            "sessions",
            id=each,
            source=source,
            title=random.choice((None, "", "Acme")),
            model="m",
            started_at=now,
            last_activity_at=now,
        )
    for each in routines:
        row(
            database,
            "routines",
            id=each,
            name=f"Routine {each}",
            instruction="x",
            schedule="0 9 * * 5",
            timezone="UTC",
            created_at=now,
        )
    return sessions, routines


def work(
    database: sqlite3.Connection,
    random: Random,
    now: float,
    at: Callable[[], float],
    sessions: Sequence[str],
    routines: Sequence[str],
) -> list[str]:
    tasks = [f"t{n}" for n in range(random.randint(2, 50))]
    for n, each in enumerate(tasks):
        row(
            database,
            "tasks",
            id=each,
            session_id=random.choice([*sessions, "gone"]),
            message_id=0,
            instruction="x",
            trigger=random.choice(("chat", "job", "event", "round")),
            toolset=random.choice(("chat", "child", "job")),
            parent_id=random.choice([None, "gone", *tasks[:n]]),
            status=random.choice(("completed", "completed", "failed", "stopped", "running")),
            result=random.choice(("", "# Only a heading", "Done \N{SNOWMAN}")),
            created_at=at(),
            updated_at=at(),
        )
        if random.random() < 0.4:
            routine = random.choice([*routines, "gone"])
            row(
                database,
                "routine_runs",
                routine_id=routine,
                task_id=each,
                scheduled_at=now,
                occurrence=str(n),
            )
        if random.random() < 0.4:
            row(
                database,
                "execution_cards",
                task_id=each,
                routine_id=random.choice([None, "gone", *routines]),
                title="",
                scheduled_at=now,
                communication=random.choice((None, "", "Said")),
                origin_kind=random.choice(("routine", "event", "check", "follow", "rep")),
                origin_id=random.choice(("", "gone")),
            )
    for n in range(random.randint(0, 12)):
        row(
            database,
            "expired_routine_runs",
            task_id=random.choice((f"old{n}", f"t{n}")),
            routine_id=random.choice([*routines, "gone"]),
            ended=random.choice(("completed", "failed", "stopped")),
            ended_at=at(),
            words=random.choice(("", "Old words")),
        )
    return tasks


def cards(
    database: sqlite3.Connection,
    random: Random,
    now: float,
    at: Callable[[], float],
    sessions: Sequence[str],
    tasks: Sequence[str],
) -> None:
    for n in range(random.randint(0, 70)):
        kind, payload = random.choice((("email.send", EMAIL), ("calendar.change", CALENDAR)))
        row(
            database,
            "approvals",
            id=f"c{n}",
            session_id=random.choice([*sessions, "gone"]),
            tool_call_id=f"c{n}",
            account="me@x.io",
            kind=kind,
            payload=payload,
            summary="Send",
            status=random.choice(("sent", "sent", "sent", "failed", "unknown", "dismissed")),
            problem=random.choice((None, "", "Refused")),
            created_at=at(),
            decided_at=random.choice((None, at())),
            decided_by=random.choice((None, "pressed", "spoken")),
            outcome=random.choice((None, "{}", '{"undone_at": 5}')),
        )
        if random.random() < 0.5:
            row(
                database,
                "action_reviews",
                card_id=f"c{n}",
                task_id=random.choice([*tasks, "gone"]),
                authority="{}",
            )
        if random.random() < 0.5:
            by = random.choice((None, "asked", "rule", "always_allow", "auto_review"))
            row(
                database,
                "requested_actions",
                action_id=f"c{n}",
                task_id=random.choice([*tasks, "gone"]),
                allowed_by=by,
                allowed_rule="A rule" if by == "rule" else None,
            )
        if random.random() < 0.2:
            row(database, "trail_seen", id=f"card:c{n}", seen_at=now)


def memory(random: Random, at: Callable[[], float], sessions: Sequence[str]) -> None:
    paths.memories_dir().mkdir(parents=True, exist_ok=True)
    with (paths.memories_dir() / "changes.jsonl").open("w", encoding="utf-8") as lines:
        for n in range(random.randint(0, 25)):
            change = {
                "id": f"{n:012x}",
                "at": at(),
                "target": "user",
                "op": random.choice(("add", "replace", "remove", "archive")),
                "text": f"The user likes tea {n}",
                "was": None,
                "session_id": random.choice([None, "gone", *sessions]),
                "source": random.choice((None, "told")),
                "moved_from": None,
                "learning": None,
            }
            lines.write(json.dumps(change) + "\n")


def answers(database: sqlite3.Connection, now: float, limit: int) -> list[TrailListResult]:
    narrowed: list[dict[str, Any]] = [
        {},
        {"kind": "did"},
        {"kind": "learned"},
        {"unseen_results": True},
        {"unseen_results": True, "kind": "did"},
    ]
    return trail_answers(
        database, [], now=now, every_page_of=[TrailListParams(limit=limit, **n) for n in narrowed]
    )


def whole(
    database: sqlite3.Connection, zone: tzinfo, since: float
) -> tuple[list[Entry], list[Placed]]:
    return trail_kept.kept(database, zone), []


@pytest.mark.parametrize("seed", range(40))
def test_placing_answers_as_wording_everything_does(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    random = Random(seed)
    now = account(database, random)
    limit = random.choice((1, 3, 10, 50))

    placed = answers(database, now, limit)

    monkeypatch.setattr(trail_kept, "kept_since", whole)
    assert placed == answers(database, now, limit)


@pytest.mark.parametrize("seed", range(100, 120))
def test_records_gone_since_they_were_placed_are_left_out_of_a_full_page(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    random = Random(seed)
    now = account(database, random)
    zone = ZoneInfo(paths.config_file().read_text().removeprefix("timezone: ").strip())
    since = min(month_worth.month_of(None, now=now, zone=zone).start, now - 7 * DAY)
    limit = random.choice((1, 3, 10, 50))
    decided = random.sample([f"c{n}" for n in range(70)], 35)
    tasks = random.sample([f"t{n}" for n in range(50)], 25)
    worded = trail_kept.worded

    def after_deletes(database: sqlite3.Connection, ids: Iterable[str]) -> list[Entry]:
        remove(database, "approvals", "id", decided)
        remove(database, "tasks", "id", tasks)
        remove(database, "expired_routine_runs", "task_id", [f"old{n}" for n in range(6)])
        return worded(database, ids)

    with monkeypatch.context() as wording_all:
        wording_all.setattr(trail_kept, "kept_since", whole)
        [before] = trail_answers(database, [TrailListParams(limit=200)], now=now)
    assert before.next is None
    monkeypatch.setattr(trail_kept, "worded", after_deletes)
    [answer] = trail_answers(database, [TrailListParams(limit=limit)], now=now)

    left = {entry.id for entry in trail_kept.kept(database, UTC)}

    def shows(id: str, at: float | None) -> bool:
        only_placed = id.startswith("run:") or (id.startswith("card:") and (at or now) < since)
        return id in left or not only_placed

    expected = [record.id for record in before.records if shows(record.id, record.at)]
    assert [record.id for record in answer.records] == expected[:limit]
    assert (answer.next is not None) == (len(expected) > limit)


def remove(database: sqlite3.Connection, table: str, column: str, ids: Collection[str]) -> None:
    database.execute(
        f"DELETE FROM {table} WHERE {column} IN (SELECT value FROM json_each(?))",
        (json.dumps(list(ids)),),
    )


def person(n: int, note: str) -> str:
    return (
        f"---\nkind: person\nname: Person {n}\nhandles:\n- p{n}@acme.com\nupdated: 2026-10-23\n"
        f"---\n\n# Person {n}\n\n- {note}\n\nUncertainties: none.\n"
    )


def writes(n: int, note: str) -> None:
    path = f"people/p{n}.md"
    now = read(path)
    write(
        [Change(path, person(n, note), now.version if now else None)],
        by="atlas",
        why=note,
        from_code=True,
    )


def another_process_writes(n: int, note: str) -> None:
    process = multiprocessing.get_context("spawn").Process(target=writes, args=(n, note))
    process.start()
    process.join(HANG_GUARD)
    assert process.exitcode == 0


def undoes() -> None:
    rolodex_history.undo(rolodex_history.history()[0].id, by="user", why="undo")


def forgets(n: int) -> None:
    forget(
        lines=[f"Person {n}", f"p{n}@acme.com"],
        pages=[f"people/p{n}.md"],
        why="forgot someone",
        today=date(2026, 10, 23),
    )


def rewrites() -> None:
    """The newest change made over with other words, as someone's own git would."""
    rolodex_pages.git(
        paths.rolodex_dir(), "commit", "-q", "--amend", "--allow-empty", "-m", "again\n\nBy: atlas"
    )


def is_replaced(random: Random) -> None:
    """The folder put back from an older copy, over whatever changed since."""
    folder, copy = paths.rolodex_dir(), paths.rolodex_dir().with_name("copy")
    if copy.exists():
        shutil.rmtree(folder)
        copy.rename(folder)
    else:
        shutil.copytree(folder, copy)
        writes(random.randrange(5), f"after the copy {random.random()}")


@pytest.mark.parametrize("seed", range(4))
def test_the_rolodexs_updates_read_as_its_folder_stands(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    def updated() -> list[Entry]:
        return page_updates(database, UTC)

    def read_afresh() -> list[Entry]:
        with monkeypatch.context() as no_head:
            no_head.setattr(rolodex_pages, "head", lambda: None)
            return updated()

    random = Random(seed)
    for n in range(5):
        writes(n, f"met {seed}")
    updated()
    steps = ["write", "write", "other", "undo", "forget", "rewrite", "replace", "replace"]
    random.shuffle(steps)
    for step in steps:
        n, note = random.randrange(5), f"{step} {random.random()}"
        match step:
            case "write":
                writes(5 + n, note)
            case "other":
                another_process_writes(10 + n, note)
            case "undo":
                writes(15 + n, note)
                updated()
                undoes()
            case "forget":
                forgets(n)
            case "rewrite":
                rewrites()
            case _:
                is_replaced(random)

        assert updated() == read_afresh(), step
        assert updated() == updated(), step
