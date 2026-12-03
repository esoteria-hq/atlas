"""How long the model's past-chat search (`SearchPastChats`) takes on a large profile, and whether
a change to its query returns the same chats in the same order.

Run by hand, never from scripts/check or the tests; it makes no calls and writes only a throwaway
ATLAS_HOME, deleted when it ends. It builds a profile through every migration with 2,000 chats
of 200 messages each (400,000), every chat's title holding "renewal", one in five of them "acme",
and a few messages naming a company. Then it times `store.session_search.matching_messages` as
the tool calls it (its first 300 chats), and keeps every matching chat of each search with its
rank:

    uv run python scripts/probe_past_chat_search.py --out /tmp/after.json

To set a change to the search beside the commit before it, run the same probe with that commit's
engine first on the path (a worktree of it), then compare. The comparison fails unless both list
every matching chat in the same order, but for messages of equal rank, which SQLite may list in
any order and of which either may be a chat's best.

    git worktree add /tmp/before <commit>
    PYTHONPATH=/tmp/before uv run python scripts/probe_past_chat_search.py --out /tmp/before.json
    uv run python scripts/probe_past_chat_search.py --compare /tmp/before.json /tmp/after.json

The search returns no rank, so the probe asks the index for each row's rank itself, with the
search's own column weights and message columns; the SQL around them is the probe's.
"""

import argparse
import json
import os
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

os.environ["ATLAS_HOME"] = tempfile.mkdtemp(prefix="atlas-past-chat-search-probe-")

from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.search import match_expression
from atlas.store.session_search import (
    _MESSAGE_COLUMNS,  # pyright: ignore[reportPrivateUsage] - the probe ranks rows as the search does
    _WEIGHTS,  # pyright: ignore[reportPrivateUsage] - the probe ranks rows as the search does
    MessageMatch,
    matching_messages,
)

CHATS, MESSAGES = 2_000, 200
SCAN = 300
QUERIES = ("renewal", "acme", "renewal pricing", "acme OR globex", "pricing NOT acme")
COMPANIES = ("acme", "globex", "initech", "umbrella", "hooli")
WORDS = [
    *("the", "quarter", "numbers", "plan", "call", "send", "deck", "pricing", "review", "team"),
    *("pilot", "contract", "seats", "discount", "budget", "timeline", "legal", "security"),
    *("onboarding", "renewal", "week", "monday", "follow", "notes", "owner", "agreed"),
]


def build() -> None:
    chooser = random.Random(515)
    database = connect()
    for chat in range(CHATS):
        session_id = f"chat-{chat}"
        sessions.create_session(database, session_id, source="chat", model="probe", now=chat)
        company = "acme" if chat % 5 == 0 else COMPANIES[chat % len(COMPANIES)]
        sessions.set_title(database, session_id, f"{company} renewal pricing", source="llm")
        database.executemany(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            [
                (
                    session_id,
                    "user" if nth % 2 == 0 else "assistant",
                    " ".join(chooser.choices(WORDS, k=chooser.randint(20, 60)))
                    + (f" {chooser.choice(COMPANIES)}" if nth % 50 == 0 else ""),
                    chat + nth / 1000,
                )
                for nth in range(MESSAGES)
            ],
        )
        database.commit()
    database.close()


def search(database: sqlite3.Connection, query: str, limit: int) -> list[MessageMatch]:
    return matching_messages(
        database, query, roles=("user", "assistant"), leave_out="none", limit=limit
    )


def ranked(database: sqlite3.Connection, query: str) -> list[list[Any]]:
    """Every matching chat in the order the search lists them: title-only or not, its score, the
    chat and the message."""
    expression = match_expression(query, not_within=_MESSAGE_COLUMNS)
    rows: list[list[Any]] = []
    for match in search(database, query, CHATS):
        title_only, score = database.execute(
            "SELECT rowid NOT IN (SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?),"
            f" bm25(messages_fts, {_WEIGHTS}) FROM messages_fts"
            " WHERE messages_fts MATCH ? AND rowid = ?",
            (f"{_MESSAGE_COLUMNS} : ({expression})", expression, match.message_id),
        ).fetchone()
        rows.append([title_only, score, match.session_id, match.message_id, match.snippet])
    return rows


def measure(out: Path) -> None:
    started = time.perf_counter()
    build()
    took = time.perf_counter() - started
    print(f"built {CHATS * MESSAGES:,} messages in {CHATS:,} chats in {took:.0f} s")
    database = connect()
    kept: dict[str, Any] = {}
    for query in QUERIES:
        times: list[float] = []
        for _ in range(3):
            started = time.perf_counter()
            search(database, query, SCAN)
            times.append(time.perf_counter() - started)
        seconds = statistics.median(times)
        kept[query] = {"seconds": seconds, "rows": ranked(database, query)}
        print(f"{query!r}: {seconds:.2f} s")
    database.close()
    out.write_text(json.dumps(kept))


def alike(before: list[list[Any]], after: list[list[Any]]) -> str:
    for name, rows in (("before", before), ("after", after)):
        ranks = [row[:2] for row in rows]
        if ranks != sorted(ranks):
            return f"DIFFERENT: {name} is out of rank order"
    if sorted(row[:3] for row in before) != sorted(row[:3] for row in after):
        return "DIFFERENT: other chats"
    moved = sum(one != other for one, other in zip(before, after, strict=True))
    other_best = len({tuple(row) for row in after} - {tuple(row) for row in before})
    return (
        f"same chats, same order ({moved} of equal rank in another order,"
        f" {other_best} chats' best message another of equal rank)"
    )


def compare(before_file: Path, after_file: Path) -> int:
    before, after = json.loads(before_file.read_text()), json.loads(after_file.read_text())
    same = True
    for query in QUERIES:
        then, now = before[query], after[query]
        verdict = alike(then["rows"], now["rows"])
        same = same and not verdict.startswith("DIFFERENT")
        print(f"{query!r}: {now['seconds']:.2f} s after, {then['seconds']:.2f} s before; {verdict}")
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Time and compare past-chat search.")
    parser.add_argument("--out", type=Path, help="where to keep this engine's searches")
    parser.add_argument("--compare", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    arguments = parser.parse_args()
    try:
        if arguments.compare:
            return compare(*arguments.compare)
        measure(arguments.out or Path(tempfile.gettempdir()) / "past-chat-search.json")
        return 0
    finally:
        shutil.rmtree(os.environ["ATLAS_HOME"], ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
