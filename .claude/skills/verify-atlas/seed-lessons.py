"""Seed a verify-atlas run with a Cards log worth a lesson or an offer (features/proactivity.md, The
Lessons review and Lessons offers). Each story is Wake-ups of Atlas's own work, each started by an
email on a thread of its own and holding a reply drafted for the user's yes, recorded the way the
engine records it (`observations.receive` and `admit`, the Wake-up's card as
`proactive.events.enqueue` inserts it, `approvals.create_card`, `action_reviews.bind`,
`card_seen.mark`), all in one transaction. No model and no account.

- `ci` (the default): five CI failure emails from GitHub, one a day over the last five days, each
  draft seen an hour after it came and left, its task waiting on the user, so the engine runs none
  of it and a Send fails on its made-up connection.
- `ci-weeks`: the same over two weeks and more (six drafts, 16 to 1 days ago), and the "bring less"
  lesson they hold up already in LESSONS.md, as an earlier review wrote it: a "Stop bringing
  these?" offer is due.
- `dana`: eight emails from Dana Lee, one a day, each reply drafted to her, seen and sent as Atlas
  wrote it (recorded sent, nothing goes out): a "Send these without asking?" offer is due.
- `dana-reyes`: the same for the live fixture's Dana Reyes (dana@northwind.io, whom
  `fixture dana-again` writes as), drafted on the run's own connected Google account, so the
  Allow rule the offer's yes saves covers the next reply to her there.
- `still-want`: the Preference "Tell me about every CI failure on my pull requests." and ten CI
  failure drafts over the last twelve days, each seen and left: a "Still want these?" offer is due.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python
…`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-lessons.py [story]

It prints each draft's card id by its thread."""

import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas import config
from atlas.memory import lessons, rep_word
from atlas.memory.lessons import Add, Evidence
from atlas.store import (
    action_reviews,
    approvals,
    card_seen,
    connections,
    db,
    observations,
    sessions,
    tasks,
    vault,
)

# Writes test data, so only into the profile ATLAS_HOME names, never the developer's own ~/.atlas.
if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home (.verify/<run>/home).")

DAY = 24 * 3600.0
GITHUB = "notifications@github.com"
DANA = "Dana Lee <dana@globex.com>"
QUIETLY = "CI failure mail from GitHub: bring it quietly."
WANTED = "Tell me about every CI failure on my pull requests."


def drafted(
    database: sqlite3.Connection,
    *,
    thread: str,
    sender: str,
    subject: str,
    to: str,
    at: float,
    connection: str = "google-1",
    account: str = "me@example.com",
) -> tuple[str, str]:
    """An email on `thread`, a Wake-up with its card, and the reply it drafted to `to`; the
    draft's card id and its task's."""
    version = uuid.uuid4().hex
    change = observations.Observation(
        "mail.changed",
        connection,
        version,
        version,
        at,
        {
            "message": {"thread_id": thread, "subject": subject, "sender": {"address": sender}},
            "from_user": False,
        },
    )
    row = observations.receive(database, change, at).id
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source="event", model=config.language_model().model, now=at
    )
    message = sessions.add_message(
        database, session, sessions.Message("user", f"A new email: {subject}"), now=at
    )
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=f"Look into {subject}",
        trigger="event",
        toolset="wake_up",
        owner="seed",
        now=at,
    )
    observations.admit(database, row, task.id)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "visible,shown_at) VALUES(?,NULL,?,?,'event',?,1,?)",
        (task.id, subject, at, row, at),
    )
    draft = approvals.create_card(
        database,
        session_id=session,
        tool_call_id=f"draft-{task.id}",
        connection_id=connection,
        account=account,
        kind="email.send",
        payload={
            "to": [to],
            "cc": [],
            "bcc": [],
            "attachments": [],
            "subject": f"Re: {subject}",
            "body": "Thanks, I'll look into it today.\n",
        },
        summary=f"Email to {to}: Re: {subject}",
        now=at,
    )
    action_reviews.bind(database, draft.id, task)
    return draft.id, task.id


def left(database: sqlite3.Connection, pull: int, at: float) -> str:
    """A CI failure email on its pull request's thread and the reply it drafted, seen an hour later
    and left waiting."""
    card, task = drafted(
        database,
        thread=f"ci-pr-{pull}",
        sender=GITHUB,
        subject=f"Run failed: CI on PR #{pull}",
        to=GITHUB,
        at=at,
    )
    database.execute(
        "UPDATE tasks SET status='waiting',wait_reason='approval',owner=NULL WHERE id=?", (task,)
    )
    card_seen.mark(database, [(card, "approval")], now=at + 3600)
    return card


def sent_as_written(
    database: sqlite3.Connection,
    n: int,
    at: float,
    *,
    to: str = DANA,
    google: connections.Connection | None = None,
) -> str:
    """An email from Dana and the reply drafted to her, seen ten minutes later and sent as Atlas
    wrote it; its work done. On `google`'s account when given, else a made-up one."""
    where = {"connection": google.id, "account": google.address} if google else {}
    card, task = drafted(
        database,
        thread=f"dana-{n}",
        sender=to.split("<")[-1].rstrip(">"),
        subject=f"Pilot, week {n}",
        to=to,
        at=at,
        **where,
    )
    card_seen.mark(database, [(card, "approval")], now=at + 600)
    found = approvals.find_card(database, card)
    assert found is not None
    approvals.start_sending(database, card, found.payload, now=at + 1200, by="pressed")
    approvals.finish(database, card, "sent", result_id=f"seeded-{n}")
    database.execute("UPDATE tasks SET status='completed',owner=NULL WHERE id=?", (task,))
    return card


def main() -> None:
    story = sys.argv[1] if len(sys.argv) > 1 else "ci"
    now = time.time()
    made: dict[str, str] = {}
    with closing(db.connect()) as database, db.transaction(database):
        if story == "ci":
            for days, pull in enumerate((512, 518, 523, 530, 541), start=1):
                made[f"ci-pr-{pull}"] = left(database, pull, now - (6 - days) * DAY - 3600)
        elif story == "ci-weeks":
            for ago, pull in zip(
                (16, 13, 10, 7, 4, 1), (612, 618, 623, 630, 641, 650), strict=True
            ):
                made[f"ci-pr-{pull}"] = left(database, pull, now - ago * DAY - 3600)
        elif story == "dana":
            for n in range(1, 9):
                made[f"dana-{n}"] = sent_as_written(database, n, now - (9 - n) * DAY)
        elif story == "dana-reyes":
            google = next(
                (one for one in connections.list_connections(database) if one.provider == "google"),
                None,
            )
            if google is None:
                sys.exit("Connect Google first (fixture connect).")
            for n in range(1, 9):
                made[f"dana-{n}"] = sent_as_written(
                    database,
                    n,
                    now - (9 - n) * DAY,
                    to="Dana Reyes <dana@northwind.io>",
                    google=google,
                )
        elif story == "still-want":
            for ago, pull in zip(range(12, 2, -1), range(700, 710), strict=True):
                made[f"ci-pr-{pull}"] = left(database, pull, now - ago * DAY - 3600)
        else:
            sys.exit(f"No story {story!r}: ci, ci-weeks, dana, dana-reyes or still-want.")
    if story == "still-want":

        def kept_out(lines: list[str]) -> vault.MemoryRefusal | None:
            with closing(db.connect()) as database:
                return vault.memory_refusal(database, lines)

        rep_word.add_line(
            "preferences", WANTED, at=datetime.now(UTC) - timedelta(days=13), kept_out=kept_out
        )
    if story == "ci-weeks":
        at = datetime.now(UTC) - timedelta(days=17)
        evidence = Evidence((at - timedelta(days=10)).date(), at.date(), 4, 0, 0, ())
        lessons.edit(
            [Add("bring_less", QUIETLY, evidence, "CI failure drafts were seen and left.")],
            by="review",
            now=at,
            forgotten=lambda _: False,
        )
        # The review that wrote it ended well, so the next one never tells of it again.
        with closing(db.connect()) as database, db.transaction(database):
            database.execute(
                "INSERT INTO job_runs (job_id, started_at, finished_at, status)"
                " VALUES ('lessons.review', ?, ?, 'ok')",
                (at.timestamp(), at.timestamp() + 1),
            )
    print(json.dumps(made))


main()
