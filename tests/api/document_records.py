"""What Atlas wrote, recorded for the Documents tests the way the engine records it."""

import hashlib
import json
import uuid
from contextlib import closing
from datetime import datetime

from atlas.store import brief_titles, canvases, published_files, routines, sessions, tasks
from atlas.store.db import connect, transaction
from atlas.store.sessions import Source


def work(
    source: Source, title: str, at: datetime, *, parent: tasks.Task | None = None
) -> tasks.Task:
    """A piece of work in a new session of `source` named `title`; given its `parent`, a
    Subagent's task under it."""
    now = at.timestamp()
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source=source, model="gpt", now=now)
        sessions.set_title(database, session, title, source="rep")
        message = sessions.add_message(database, session, sessions.Message("user", title), now=now)
        return tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=title,
            trigger=source,
            toolset=source,
            owner="atlas",
            now=now,
            parent_id=parent.id if parent else None,
        )


def helper_of(parent: tasks.Task, at: datetime) -> tasks.Task:
    """A Subagent `parent` started, in a job session of its own as delegation makes it."""
    return work("job", "Build the deck", at, parent=parent)


def discussion_of(card: tasks.Task, at: datetime) -> tasks.Task:
    """The user's discussion of `card`'s card (`execution.ask`), in a session of its own."""
    asked = work("job", "Make me a one-pager of this", at)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE execution_cards SET discussion_session_id=? WHERE task_id=?",
            (asked.session_id, card.id),
        )
        database.execute("INSERT INTO execution_followups VALUES(?,?)", (asked.id, card.id))
    return asked


def canvas(task: tasks.Task, title: str, at: datetime) -> str:
    """A version of a new Canvas titled `title` that `task` wrote, its published file's id."""
    with closing(connect()) as database:
        canvas_id = canvases.new(database, title, at.timestamp())
    return canvas_version(task, canvas_id, title, at)


def canvas_version(task: tasks.Task, canvas_id: str, title: str, at: datetime) -> str:
    """A new version of the Canvas `canvas_id`, now titled `title`, its published file's id."""
    file_id = published(task, title + published_files.CANVAS, at, f"export default '{at}'")
    with closing(connect()) as database:
        canvases.add_version(
            database,
            canvas_id,
            source="export default 1",
            module="module",
            file_id=file_id,
            title=title,
            now=at.timestamp(),
        )
    return file_id


def published(
    task: tasks.Task, name: str, at: datetime, words: str | bytes = "Words", *, sent: bool = True
) -> str:
    """A file `task` published as `name`, its id: sent to the user (SendToUser attached it), or,
    not `sent`, a file made on the way that never reached them."""
    content = words.encode() if isinstance(words, str) else words
    with closing(connect()) as database:
        file_id = published_files.publish(
            database,
            task_id=task.id,
            session_id=task.session_id,
            name=name,
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=at.timestamp(),
        ).id
        if sent:
            published_files.mark_sent(database, [file_id], at.timestamp())
        return file_id


def sent(file_id: str, at: datetime) -> None:
    """The chat sent the user the file `file_id` (SendToUser attached it), as it delivers what
    it made."""
    with closing(connect()) as database:
        published_files.mark_sent(database, [file_id], at.timestamp())


def routine(name: str, at: datetime, routine_id: str | None = None) -> str:
    """A routine named `name`, its id."""
    with closing(connect()) as database:
        return routines.save(
            database,
            routine_id=routine_id,
            name=name,
            instruction="Read the pipeline",
            schedule="0 9 * * 1",
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=at.timestamp(),
        ).id


def atlas_s_own_work(heading: str, at: datetime) -> tasks.Task:
    """Work Atlas started on its own (a change it noticed), with its card's heading."""
    task = work("event", "A change Atlas noticed", at)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,'connection',?)",
            (task.id, heading, at.timestamp(), uuid.uuid4().hex),
        )
    return task


def run_of(routine_id: str, at: datetime) -> tasks.Task:
    """A run of the routine `routine_id`, in a job session of its own as the scheduler makes it."""
    task = work("job", "Run", at)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)",
            (routine_id, task.id, at.timestamp(), uuid.uuid4().hex),
        )
    return task


def card_of_run(run: tasks.Task, routine_id: str, at: datetime) -> None:
    """The card of the routine run `run`, as the scheduler makes it."""
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at) VALUES(?,?,?,?)",
            (run.id, routine_id, "Run", at.timestamp()),
        )


def brief(
    kind: str,
    *,
    for_date: str,
    at: datetime,
    starts_at: str | None = None,
    reads: tuple[tuple[str, object, bool], ...] = (),
    title: str | None = None,
    meeting_title: str | None = None,
    body: str = "Words",
) -> str:
    """A written brief edition whose run made `reads` (tool, answer, finished), in order; its id.
    Its title is `title`, else its kind and `meeting_title`'s, else its kind and day."""
    task = work("event", "Write the brief", at)
    identity = uuid.uuid4().hex
    titled = (
        f"{kind} {for_date}" if meeting_title is None else brief_titles.title(kind, meeting_title)
    )
    with closing(connect()) as database:
        for number, (tool, answer, finished) in enumerate(reads):
            call = f"call-{number}"
            tasks.start_step(database, task, call, tool, "{}")
            if finished:
                tasks.complete_step(database, task, call, json.dumps(answer))
        with transaction(database):
            database.execute(
                "INSERT INTO briefs(id,kind,occurrence,meeting_id,starts_at,for_date,title,"
                "meeting_title,created_at,task_id,skill_id,skill_version,body) "
                "VALUES(?,?,?,NULL,?,?,?,?,?,?,'s','1',?)",
                (
                    identity,
                    kind,
                    identity,
                    starts_at,
                    for_date,
                    title or titled,
                    meeting_title,
                    at.timestamp(),
                    task.id,
                    body,
                ),
            )
    return identity
