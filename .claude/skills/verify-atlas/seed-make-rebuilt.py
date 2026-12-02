"""Seed a verify-atlas run with what ESO-163's user saw on Make: yesterday's picture, made in a chat
of its own ("Deer"), and today a chat ("Referral program") that saved the same Word document four
times over two asks, with a sheet beside it. Each save is a file of its own, as Atlas publishes
one each time it writes a file again under its name. And what ESO-437's user saw: a chat ("Fabrikam
kickoff") whose deck its storyboard Subagent, the chat itself and its build Subagent each saved,
each Subagent in a session of its own. No model key needed.

Usage, from the repo root (then go Home, `$V reload` and open Make, which keeps its last read):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-make-rebuilt.py
"""

import base64
import hashlib
import os
import sys
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from atlas import config
from atlas.store import db, published_files, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
DOCUMENT = "Atlas Referral Program - Draft v1.docx"
SHEET = "Atlas Referral Tracker.xlsx"
DECK = "fabrikam-kickoff.pptx"


def _chat(database, title: str, at: float, asks: list[list[tuple[str, bytes]]]) -> None:
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source="chat", model=config.language_model().model, now=at
    )
    sessions.set_title(database, session, title, source="rep")
    for turn, saves in enumerate(asks):
        asked_at = at + turn * 300
        asked = f"{title}, take {turn + 1}"
        message = sessions.add_message(
            database, session, sessions.Message("user", asked), now=asked_at
        )
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=asked,
            trigger="chat",
            toolset="chat",
            owner="seed",
            now=asked_at,
        )
        for step, (name, content) in enumerate(saves):
            _save(database, task, name, content, asked_at + 30 * (step + 1))
        tasks.finish(database, task, "completed", now=asked_at + 200)


def _save(database, task: tasks.Task, name: str, content: bytes, at: float) -> None:
    file_id = published_files.publish(
        database,
        task_id=task.id,
        session_id=task.session_id,
        name=name,
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=at,
    ).id
    published_files.mark_sent(database, [file_id], at)


def _task(database, session: str, asked: str, at: float, parent: tasks.Task | None) -> tasks.Task:
    message = sessions.add_message(database, session, sessions.Message("user", asked), now=at)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=asked,
        trigger="job" if parent else "chat",
        toolset="child" if parent else "chat",
        owner="seed",
        now=at,
        parent_id=parent.id if parent else None,
        subagent_type="knowledgeWork" if parent else None,
    )


def _deck_with_subagents(database, at: float) -> None:
    """Chat `Fabrikam kickoff`: its storyboard Subagent saves the deck, then the chat, then its
    build Subagent twice, then the chat again, as ESO-437's run did."""
    session = uuid.uuid4().hex
    model = config.language_model().model
    sessions.create_session(database, session, source="chat", model=model, now=at)
    sessions.set_title(database, session, "Fabrikam kickoff", source="rep")
    chat = _task(database, session, "3 slides for my fabrikam kickoff", at, None)
    subagents: list[tasks.Task] = []
    for asked, minute in (("Storyboard the deck", 1), ("Build the slides", 4)):
        subagent_session = uuid.uuid4().hex
        sessions.create_session(database, subagent_session, source="job", model=model, now=at)
        task = _task(database, subagent_session, asked, at + minute * 60, chat)
        subagents.append(task)
        tasks.finish(database, task, "completed", now=at + minute * 60 + 120)
    storyboarding, building = subagents
    for task, saved_at in (
        (storyboarding, at + 90),
        (chat, at + 150),
        (building, at + 270),
        (building, at + 285),
        (chat, at + 400),
    ):
        _save(database, task, DECK, f"kickoff, saved at {saved_at}".encode(), saved_at)
    tasks.finish(database, chat, "completed", now=at + 420)


def main() -> None:
    now = time.time()
    yesterday_noon = (
        datetime.fromtimestamp(now).replace(hour=12, minute=0, second=0, microsecond=0)
        - timedelta(days=1)
    ).timestamp()
    # One transaction: a task the engine saw begun but not finished would be taken up as new work.
    with closing(db.connect()) as database, db.transaction(database):
        _chat(database, "Deer", yesterday_noon, [[("deer-on-a-night-road.png", PNG)]])
        _chat(
            database,
            "Referral program",
            now - 1800,
            [
                [(DOCUMENT, b"draft, save 1"), (DOCUMENT, b"draft, save 2"), (SHEET, b"tracker")],
                [(DOCUMENT, b"draft, save 3"), (DOCUMENT, b"draft, save 4")],
            ],
        )
        _deck_with_subagents(database, now - 900)
    print(
        "seeded yesterday's picture, today's document saved four times, and today's deck the"
        " chat and its two Subagents saved five times"
    )


if __name__ == "__main__":
    main()
