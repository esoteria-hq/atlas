"""Seed a verify-atlas run with one picture, one deck, one document and one sheet, published in a
finished chat ("Pieces"), so Make's gallery shows four pieces and its filter row folds Documents
and Sheets into More. No model key needed.

Usage, from the repo root (then go Home, `$V reload` and open Make, which keeps its last read):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-make.py
"""

import base64
import hashlib
import time
import uuid
from contextlib import closing

from atlas import config
from atlas.store import db, published_files, sessions, tasks

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PIECES = [
    ("Bottle.png", PNG),
    ("Q4 recap.pptx", b"deck"),
    ("Pilot plan.docx", b"document"),
    ("Pipeline.xlsx", b"sheet"),
]


def main() -> None:
    now = time.time()
    # One transaction: a task the engine saw begun but not finished would be taken up as new work.
    with closing(db.connect()) as database, db.transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(
            database, session, source="chat", model=config.language_model().model, now=now - 600
        )
        sessions.set_title(database, session, "Pieces", source="rep")
        asked = "Make me some pieces"
        message = sessions.add_message(
            database, session, sessions.Message("user", asked), now=now - 600
        )
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=asked,
            trigger="chat",
            toolset="chat",
            owner="seed",
            now=now - 600,
        )
        for name, content in PIECES:
            file_id = published_files.publish(
                database,
                task_id=task.id,
                session_id=session,
                name=name,
                content=content,
                digest=hashlib.sha256(content).hexdigest(),
                now=now - 500,
            ).id
            published_files.mark_sent(database, [file_id], now - 500)
        tasks.finish(database, task, "completed", now=now - 500)
    print(f"seeded {len(PIECES)} pieces")


if __name__ == "__main__":
    main()
