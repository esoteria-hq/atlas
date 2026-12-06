"""The coding jobs a task launched (`tools.coding_agent`), followed until a run of its chat has
been told how each ended, as background commands are (`store.background_commands`): what is told
comes from the job's receipt, read by its id, so it survives the engine restarting or losing the
cloud computer meanwhile. A task waits on them (`WAIT`) when its run answers before they end and is
woken when one ends. Only the user's Stop ends following a job: a job is read until it ends
whatever became of the turn that launched it, and the end of one whose turn is over (it answered,
failed or was cut short; or it was a job the user allowed on its card) is handed to the chat
(`ends_unheard`, `handed_over`). A job keeps the task its place knows it by (`runs_as`: the one
that launched it, or that took it over with a follow-up), which every ask of the cloud computer
names, apart from the task told its end (`task_id`), which a hand-over moves. A follow-up to a job
that ended follows it again for the task that sent it, whose run is told the new end in place of
the first (`followed_up`). A job's model relay tokens are renewed each time a read shows it working,
a lapsed one included, and end with it. The user's Stop drops what is still untold and ends the
tokens of every job of the stopped tasks; the chat's Stop does so for every job the chat launched
that hasn't ended (`stop_unfinished_in`), and a Stop that came while a launch waited, for that job
(`stopped`). Each job dropped before it ended owes a Stop where it runs, on the cloud computer or
the user's Mac, until one lands (`stops_due`, `stop_sent`). A job on the user's Mac keeps the
Device it runs on, which alone tells its end. Each change to how a job stands goes to the one
listener installed (`show_changes_with`: its card in the chat)."""

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from atlas.coding_agent_kinds import MAC, CodingAgentName, Place
from atlas.coding_job_results import Changes, Result, changes_of, from_kept
from atlas.store import background_commands, coding_job_repositories, coding_job_tokens, tasks
from atlas.store.coding_job_allowance import said_at_the_end
from atlas.store.db import transaction
from atlas.store.notifications import record as record_notice
from atlas.text_security import redact

# The wait of a task whose run ended while a coding job it launched was still working.
WAIT: Final = "coding-job"
# How the line telling a run of a job's end begins (`harness.coding_job_news.take`), so a turn
# that heard it can be told from one that only names the chat's jobs (`tools.coding_job_mentions`).
NEWS_LEAD: Final = "[Coding job “"


def news_names(job_id: str) -> str:
    """How that line names its job, after its title, so a turn's closing words can show the card
    of each job it heard of (`tools.coding_job_mentions.jobs_worked_on`)."""
    return f"(job_id {job_id},"


# How much of a coding agent's summary is kept to tell.
SUMMARY_KEPT = 4000
# The task a job's place knows it by; a job kept before it was named runs as its task.
_RUNS_AS = "COALESCE(runs_as,task_id)"
# A Repository as GitHub names it; anything else a job's `repo` holds is a new project's folder.
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# What started a task's run of a job: its session's source (chat, routine, ...), by the task's id.
_STARTED_BY = "(SELECT s.source FROM tasks t JOIN sessions s ON s.id=t.session_id WHERE t.id=?)"


def _untold(of: str = "") -> str:
    """The condition on a row (`of` its table's alias and a dot) that holds an end untold."""
    return f"{of}dropped=0 AND {of}outcome IS NOT NULL AND {of}outcome_told=0"


@dataclass(frozen=True)
class Job:
    """A coding job as the engine keeps it, with its result once read."""

    job_id: str
    task_id: str
    agent: CodingAgentName
    place: Place
    repo: str
    title: str
    work_branch: str | None
    started_at: float
    result: Result | None
    # The launch step it came from, and how it stands as last read: waiting its turn, starting,
    # working, how it ended, or stopped once its task was.
    tool_call_id: str = ""
    state: str = "starting"
    # The user's Mac it runs on (`place` mac), by its Device id; None on the cloud computer.
    device_id: str | None = None
    # When it was archived (kept from lists) and deleted (gone from every list); None if not.
    archived_at: float | None = None
    deleted_at: float | None = None
    # What it changed as last read while it works (its end's own counts once it ended).
    changes: Changes | None = None
    # The model the user asked for, and the names of the user's secrets set for each run.
    model: str | None = None
    secret_names: tuple[str, ...] = ()
    # How many runs it has had, what started the latest (the session's source: chat, a routine's
    # run, a Wake-up, the Coordinator), and how many runs in a row no chat started.
    runs: int = 1
    run_by: str | None = None
    unattended_runs: int = 0
    # The task its place knows it by (the cloud computer's owner of the job); `task_id` until a
    # hand-over moves the telling of its end to a later turn. A job just launched runs as its task.
    runs_as: str = ""
    # The Project folder on the user's Mac it works in a side copy of (`~/…`); its `repo` is then
    # the project's name. None for a job in a Repository or a new project.
    folder: str | None = None
    # The platform of the computer it runs on, as that Device last said; None on the cloud
    # computer or for a Device never seen.
    platform: str | None = None

    def __post_init__(self) -> None:
        if not self.runs_as:
            object.__setattr__(self, "runs_as", self.task_id)

    @property
    def ended(self) -> bool:
        return self.result is not None

    @property
    def project(self) -> str:
        """Where its work is, as the user may be told it: its Repository, the user's Project
        folder whose side copy it works in, or a new project on the user's Mac or Linux computer
        or the cloud computer, never the folder it works in (ticket 31: the folder's path and the
        job's id reached messages)."""
        computer = "Linux computer" if self.platform == "linux" else "Mac"
        if self.folder is not None:
            return f"the project {self.repo} on the user's {computer} ({self.folder})"
        if _REPOSITORY.match(self.repo):
            return self.repo
        where = f"the user's {computer}" if self.place == MAC else "your cloud computer"
        return f"a new project on {where}"

    @property
    def counts(self) -> Changes | None:
        """Its change counts: its end's, else the last read while it works."""
        return (self.result.changes if self.result else None) or self.changes


type ShowChange = Callable[[sqlite3.Connection, Job], None]

_show: ShowChange | None = None


def show_changes_with(show: ShowChange | None) -> None:
    """Install the one listener every change to how a job stands goes through; None takes it
    away."""
    global _show
    _show = show


def _changed(database: sqlite3.Connection, job_ids: list[str]) -> None:
    if _show is None:
        return
    for job_id in job_ids:
        if (job := find(database, job_id)) is not None:
            _show(database, job)


@dataclass(frozen=True)
class Followed:
    """A job still working as far as the engine knows, with who may read its receipt: the task
    it runs as."""

    job_id: str
    agent: CodingAgentName
    task_id: str
    session_id: str
    trigger: str
    epoch: int
    give_up_at: float


def started(
    database: sqlite3.Connection,
    job: Job,
    *,
    give_up_at: float,
) -> None:
    """Follow a job the task just launched; launching the same job id again changes nothing. Its
    first run is started by the launching task's session (`run_by`), unattended unless a chat."""
    with transaction(database):
        inserted = database.execute(
            "INSERT INTO coding_jobs(job_id,task_id,runs_as,agent,place,repo,title,work_branch,"
            "give_up_at,started_at,tool_call_id,device_id,model,secret_names,folder,run_by,"
            f"unattended_runs) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,{_STARTED_BY},"
            f"CASE WHEN {_STARTED_BY}='chat' THEN 0 ELSE 1 END) "
            "ON CONFLICT(job_id) DO NOTHING",
            (
                job.job_id,
                job.task_id,
                job.task_id,
                job.agent,
                job.place,
                job.repo,
                job.title,
                job.work_branch,
                give_up_at,
                job.started_at,
                job.tool_call_id,
                job.device_id,
                job.model,
                json.dumps(list(job.secret_names)) if job.secret_names else None,
                job.folder,
                job.task_id,
                job.task_id,
            ),
        ).rowcount
    if inserted:
        _changed(database, [job.job_id])


def followed_up(
    database: sqlite3.Connection, job_id: str, *, task_id: str, give_up_at: float
) -> None:
    """A follow-up to a job whose turn ended set it working again for `task_id`, the task that
    sent it (the one that launched it, or a later one of its chat that took it over), which its
    place now knows it by too: it is followed again until that task's run is told how the
    follow-up ended, which replaces the end kept before. The user's Stop no longer holds it, as
    the follow-up is the run's own new ask. It is the job's next run, started by `task_id`'s
    session; a run no chat started adds to the runs in a row nobody watched, a chat's ends that
    streak."""
    with transaction(database):
        database.execute(
            "UPDATE coding_jobs SET task_id=?, runs_as=?, outcome=NULL, outcome_told=0, dropped=0,"
            " stop_sent=0, stopped_on_card=0, state='working', give_up_at=?, runs=runs+1,"
            f" run_by={_STARTED_BY},"
            f" unattended_runs=CASE WHEN {_STARTED_BY}='chat' THEN 0 ELSE unattended_runs+1 END"
            " WHERE job_id=?",
            (task_id, task_id, give_up_at, task_id, task_id, job_id),
        )
        coding_job_repositories.taken_over(database, job_id, task_id)
    _changed(database, [job_id])


def find(database: sqlite3.Connection, job_id: str) -> Job | None:
    rows = _jobs(database, "WHERE job_id=?", (job_id,))
    return rows[0] if rows else None


# A job a session's runs may follow: one launched in it, or, when the session is a routine's run,
# by any run of that routine (its next run follows up the job an earlier one launched).
_HERE = (
    "(task_id IN (SELECT id FROM tasks WHERE session_id=:session) OR task_id IN (SELECT task_id"
    " FROM routine_runs WHERE routine_id IN (SELECT r.routine_id FROM routine_runs r JOIN tasks t"
    " ON t.id=r.task_id WHERE t.session_id=:session)))"
)


# A job this session has as its own: one launched here (`_HERE`) or adopted by watching it.
_MINE = (
    f"({_HERE} OR job_id IN (SELECT job_id FROM coding_job_watches WHERE session_id=:session"
    " AND adopted=1))"
)


def launched_in(database: sqlite3.Connection, session_id: str) -> list[Job]:
    """The jobs runs of this session launched, oldest first; for a routine's run, those every run
    of its routine launched. A deleted one is left out."""
    return _jobs(
        database,
        f"WHERE deleted_at IS NULL AND {_HERE} ORDER BY started_at",
        {"session": session_id},
    )


def in_the_chat(database: sqlite3.Connection, session_id: str) -> list[Job]:
    """The jobs a chat's cards can show: launched in it (`launched_in`) or watched from it,
    adopted or not, oldest first; never a deleted one."""
    return _jobs(
        database,
        f"WHERE deleted_at IS NULL AND ({_HERE} OR job_id IN (SELECT job_id FROM"
        " coding_job_watches WHERE session_id=:session)) ORDER BY started_at",
        {"session": session_id},
    )


def watchers(database: sqlite3.Connection, job_id: str) -> list[str]:
    """The chats watching the job, oldest watch first."""
    rows = database.execute(
        "SELECT session_id FROM coding_job_watches WHERE job_id=? ORDER BY since", (job_id,)
    ).fetchall()
    return [session_id for (session_id,) in rows]


def show_again(database: sqlite3.Connection, job_id: str) -> None:
    """Something its card shows changed outside the job's own row (its pull request's state):
    the card goes out again."""
    _changed(database, [job_id])


def launched_here(database: sqlite3.Connection, job_id: str, session_id: str) -> Job | None:
    """The job, when a run of this session launched it, or, for a routine's run, any run of its
    routine, or this session adopted it by watching it; else None. Never a deleted one."""
    rows = _jobs(
        database,
        f"WHERE job_id=:job AND deleted_at IS NULL AND {_MINE}",
        {"job": job_id, "session": session_id},
    )
    return rows[0] if rows else None


def listed(
    database: sqlite3.Connection,
    session_id: str,
    *,
    everyone: bool,
    archived: bool,
    limit: int,
) -> list[Job]:
    """The job list: the jobs this session has as its own (launched here, by its routine, or
    adopted), or every job (`everyone`); archived ones only with `archived`; never a deleted one;
    the newest `limit`, newest first."""
    where = ["deleted_at IS NULL"]
    if not everyone:
        where.append(_MINE)
    if not archived:
        where.append("archived_at IS NULL")
    return _jobs(
        database,
        f"WHERE {' AND '.join(where)} ORDER BY started_at DESC, rowid DESC LIMIT :limit",
        {"session": session_id, "limit": limit},
    )


def with_pull_request(database: sqlite3.Connection, url: str) -> list[Job]:
    """The jobs whose work went to the pull request at `url` (its address, without a trailing
    slash, any case), newest first, deleted ones too: the job the server opened it for, or one on
    the user's Mac whose end named it."""
    return _jobs(
        database,
        "WHERE (lower(rtrim(json_extract(outcome,'$.pr_url'),'/'))=:url OR job_id IN (SELECT"
        " job_id FROM coding_job_repositories WHERE lower(rtrim(pr_url,'/'))=:url))"
        " ORDER BY started_at DESC, rowid DESC",
        {"url": url.strip().rstrip("/").lower()},
    )


def retitle(database: sqlite3.Connection, job_id: str, title: str) -> None:
    """Rename: the job's title, used verbatim wherever it shows."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET title=? WHERE job_id=?", (title, job_id))
    _changed(database, [job_id])


def published(database: sqlite3.Connection, job_id: str, full_name: str) -> None:
    """A new project's repository is now the Repository `full_name` on the user's GitHub."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET repo=? WHERE job_id=?", (full_name, job_id))
    _changed(database, [job_id])


def archived(database: sqlite3.Connection, job_id: str, *, at: float | None) -> None:
    """Archive the job (`at`, when) or bring it back (None): an archived job is left out of lists
    and no chat watching it is told of it again."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET archived_at=? WHERE job_id=?", (at, job_id))
        if at is not None:
            database.execute("DELETE FROM coding_job_watches WHERE job_id=?", (job_id,))
    _changed(database, [job_id])


def deleted(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    """Delete the job: gone from every list and watch, its tokens ended; its row stays for the
    Trail, as What Atlas did keeps every action."""
    with transaction(database):
        database.execute(
            "UPDATE coding_jobs SET deleted_at=?, archived_at=COALESCE(archived_at,?)"
            " WHERE job_id=?",
            (now, now, job_id),
        )
        database.execute("DELETE FROM coding_job_watches WHERE job_id=?", (job_id,))
        coding_job_tokens.revoke(database, job_id=job_id, now=now)
    _changed(database, [job_id])


@dataclass(frozen=True)
class Watch:
    """A chat watching a job it didn't launch: told of the run going on when it began (`adopted`
    False), or of every later run too."""

    job_id: str
    session_id: str
    adopted: bool


def watch(
    database: sqlite3.Connection, job: Job, session_id: str, *, adopted: bool, now: float
) -> Watch:
    """Watch `job` from the chat `session_id`: told when its run going on ends, or, `adopted`,
    when each later run ends too. Watching again only ever adopts."""
    told = job.runs if job.ended else job.runs - 1
    with transaction(database):
        database.execute(
            "INSERT INTO coding_job_watches(job_id,session_id,adopted,told_runs,since)"
            " VALUES(?,?,?,?,?) ON CONFLICT(job_id,session_id) DO UPDATE SET"
            " adopted=max(adopted,excluded.adopted)",
            (job.job_id, session_id, int(adopted), told, now),
        )
        (kept,) = database.execute(
            "SELECT adopted FROM coding_job_watches WHERE job_id=? AND session_id=?",
            (job.job_id, session_id),
        ).fetchone()
    return Watch(job.job_id, session_id, bool(kept))


def unwatch(database: sqlite3.Connection, job_id: str, session_id: str) -> bool:
    """Stop the chat being told of the job; whether it watched it."""
    with transaction(database):
        return bool(
            database.execute(
                "DELETE FROM coding_job_watches WHERE job_id=? AND session_id=?",
                (job_id, session_id),
            ).rowcount
        )


def watching(database: sqlite3.Connection, job_id: str, session_id: str) -> Watch | None:
    row = database.execute(
        "SELECT adopted FROM coding_job_watches WHERE job_id=? AND session_id=?",
        (job_id, session_id),
    ).fetchone()
    return Watch(job_id, session_id, bool(row[0])) if row else None


# A watch with a run's end it hasn't been told, of a job whose run isn't this chat's own.
_WATCH_UNTOLD = (
    "w.told_runs<j.runs AND j.outcome IS NOT NULL AND j.deleted_at IS NULL"
    " AND j.task_id NOT IN (SELECT id FROM tasks WHERE session_id=w.session_id)"
)


def watched_untold(database: sqlite3.Connection) -> list[str]:
    """The chats with a watched job's end they haven't been told, each once."""
    rows = database.execute(
        "SELECT w.session_id FROM coding_job_watches w JOIN coding_jobs j"
        f" ON j.job_id=w.job_id WHERE {_WATCH_UNTOLD} GROUP BY w.session_id"
        " ORDER BY min(w.since)"
    ).fetchall()
    return [session_id for (session_id,) in rows]


def take_watched(database: sqlite3.Connection, session_id: str) -> list[Job]:
    """The jobs the chat watches whose run ended untold, oldest first, now counted as told; a
    watch that wasn't an adoption ends with it. In the transaction that writes the news."""
    news = _jobs(
        database,
        "WHERE job_id IN (SELECT w.job_id FROM coding_job_watches w JOIN coding_jobs j ON"
        f" j.job_id=w.job_id WHERE w.session_id=:session AND {_WATCH_UNTOLD}) ORDER BY started_at",
        {"session": session_id},
    )
    for job in news:
        database.execute(
            "UPDATE coding_job_watches SET told_runs=? WHERE job_id=? AND session_id=?",
            (job.runs, job.job_id, session_id),
        )
        database.execute(
            "DELETE FROM coding_job_watches WHERE job_id=? AND session_id=? AND adopted=0",
            (job.job_id, session_id),
        )
    return news


def every(database: sqlite3.Connection) -> list[Job]:
    """Every job kept, oldest first."""
    return _jobs(database, "ORDER BY started_at", ())


def following(database: sqlite3.Connection) -> list[Followed]:
    """The jobs on the cloud computer whose end hasn't been read and that no Stop dropped, each
    with the task it runs as, whatever became of the turn that launched it: the end of one whose
    turn is over goes to the chat (`ends_unheard`). A job on the user's Mac is told by the Mac
    instead."""
    rows = database.execute(
        "SELECT j.job_id,j.agent,t.id,t.session_id,t.trigger,t.epoch,j.give_up_at "
        f"FROM coding_jobs j JOIN tasks t ON t.id={_RUNS_AS} "
        "WHERE j.place<>'mac' AND j.dropped=0 AND j.outcome IS NULL ORDER BY j.started_at"
    ).fetchall()
    return [Followed(*row) for row in rows]


def stops_due(database: sqlite3.Connection, *, now: float) -> list[Job]:
    """The jobs dropped before they ended (their task stopped, the chat's Stop, a Stop while the
    launch waited) not yet stopped where they run, oldest first; none past its time limit, and
    none on a Mac it never reached."""
    return _jobs(
        database,
        "WHERE dropped=1 AND outcome IS NULL AND stop_sent=0 AND give_up_at>? "
        "AND (place<>'mac' OR device_id IS NOT NULL) ORDER BY started_at",
        (now,),
    )


def renew_on_the_mac(database: sqlite3.Connection, devices: frozenset[str], *, now: float) -> None:
    """Renew the model relay tokens of each job still running on one of the user's Macs on the
    line (`devices`, by Device id): the Mac tells only a job's end, so its being there is what
    shows the job may still work."""
    rows = database.execute(
        "SELECT job_id,device_id FROM coding_jobs WHERE place='mac' AND dropped=0 "
        "AND outcome IS NULL",
    ).fetchall()
    running = [job_id for job_id, device_id in rows if device_id in devices]
    coding_job_tokens.renew(database, job_ids=running, now=now)


def waiting_on_the_mac(database: sqlite3.Connection, devices: frozenset[str]) -> list[Job]:
    """The jobs last read waiting their turn on one of the user's Macs on the line (`devices`, by
    Device id), oldest first: the Mac tells only a job's end, so the engine reads when one
    starts."""
    found = _jobs(
        database,
        "WHERE place='mac' AND dropped=0 AND outcome IS NULL AND state='waiting' "
        "ORDER BY started_at",
        (),
    )
    return [job for job in found if job.device_id in devices]


def mac_overdue(database: sqlite3.Connection, *, now: float) -> list[str]:
    """The jobs on the user's Mac still followed past their time limit, whose end the Mac never
    told."""
    rows = database.execute(
        "SELECT job_id FROM coding_jobs WHERE place='mac' AND dropped=0 AND outcome IS NULL "
        "AND give_up_at<=? ORDER BY started_at",
        (now,),
    ).fetchall()
    return [job_id for (job_id,) in rows]


def ends_unheard(database: sqlite3.Connection) -> list[Job]:
    """The jobs, wherever they ran, whose end is still to tell to a turn that is over: one that
    answered before they ended (one the user allowed on its card ran as a call of its own), failed
    or was cut short without the user's Stop; oldest first."""
    return _jobs(
        database,
        f"WHERE {_untold()} AND task_id IN (SELECT id FROM tasks WHERE status IN "
        "('completed','failed','stopped')) ORDER BY started_at",
        (),
    )


def mac_pull_requests_unchecked(database: sqlite3.Connection) -> list[Job]:
    """The jobs on the user's Mac whose end named a pull request not yet looked for on GitHub
    (`pr_checked`), oldest first."""
    return _jobs(
        database,
        "WHERE place='mac' AND json_extract(outcome,'$.pr_url') IS NOT NULL "
        "AND pr_checked IS NOT json_extract(outcome,'$.pr_url') ORDER BY started_at",
        (),
    )


def pr_checked(database: sqlite3.Connection, job_id: str, url: str) -> None:
    """The Mac job's pull request at `url` was looked for on GitHub, kept or not."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET pr_checked=? WHERE job_id=?", (url, job_id))


def handed_over(database: sqlite3.Connection, job_id: str, *, task_id: str) -> None:
    """The job's end still to tell, and its later follow-ups, are `task_id`'s now; its place
    still knows it by the task it runs as (`runs_as`). In the caller's transaction."""
    database.execute("UPDATE coding_jobs SET task_id=? WHERE job_id=?", (task_id, job_id))


def stop_sent(database: sqlite3.Connection, job_id: str) -> None:
    """Where the job runs ended it after its task's Stop (or no longer has it)."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET stop_sent=1 WHERE job_id=?", (job_id,))


def observed(database: sqlite3.Connection, job_id: str, result: Result, *, now: float) -> None:
    """Keep what a read of the job's receipt shows once it has ended, and end its tokens; a read
    that shows it working renews them. A dropped job, or one already ended, keeps what it had."""
    with transaction(database):
        changed = _observe(database, job_id, result, now=now)
    if changed:
        _changed(database, [job_id])


def heard(database: sqlite3.Connection, job_id: str, result: Result, *, now: float) -> None:
    """The run read the receipt itself (launching, asking after or cancelling the job): what it
    shows is kept and counts as told."""
    with transaction(database):
        changed = _observe(database, job_id, result, now=now)
        database.execute(
            "UPDATE coding_jobs SET outcome_told=1 WHERE job_id=? AND outcome IS NOT NULL",
            (job_id,),
        )
    if changed:
        _changed(database, [job_id])


def take_news(database: sqlite3.Connection, task_id: str) -> list[Job]:
    """The task's jobs that ended untold, oldest first, now counted as told. Call it inside the
    transaction that writes the news into the conversation."""
    news = _jobs(database, f"WHERE task_id=? AND {_untold()} ORDER BY started_at", (task_id,))
    database.execute(
        f"UPDATE coding_jobs SET outcome_told=1 WHERE task_id=? AND {_untold()}", (task_id,)
    )
    return news


def awaited(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the task still has news to come from a coding job: one still working, or an end it
    hasn't been told."""
    return bool(
        database.execute(
            "SELECT 1 FROM coding_jobs WHERE task_id=? AND dropped=0 "
            "AND (outcome IS NULL OR outcome_told=0)",
            (task_id,),
        ).fetchone()
    )


def wake(database: sqlite3.Connection, *, now: float) -> None:
    """Ready each task waiting on its coding jobs, or on its background commands with a job's end
    to tell too, that has a job's end for its run."""
    waits = (WAIT, background_commands.WAIT)
    rows = database.execute(
        "SELECT DISTINCT t.id,t.wait_reason FROM coding_jobs j JOIN tasks t ON t.id=j.task_id "
        "WHERE t.status='waiting' AND t.wait_reason IN (?,?) AND t.stop_requested=0 "
        f"AND t.superseded=0 AND {_untold('j.')}",
        waits,
    ).fetchall()
    for wait in waits:
        if woken := [task_id for task_id, reason in rows if reason == wait]:
            tasks.wake_waiting(database, woken, wait, now=now)


def drop(database: sqlite3.Connection, task_ids: list[str], *, now: float) -> None:
    """The user stopped these tasks: their jobs are no longer read, nothing untold is told, and
    every token of their jobs ends; a job still working shows stopped and owes its Stop where it
    runs (`stops_due`). In the caller's transaction."""
    for task_id in task_ids:
        stopped = database.execute(
            "SELECT job_id FROM coding_jobs WHERE task_id=? AND dropped=0 AND outcome IS NULL",
            (task_id,),
        ).fetchall()
        database.execute(
            "UPDATE coding_jobs SET dropped=1, "
            "state=CASE WHEN outcome IS NULL THEN 'stopped' ELSE state END WHERE task_id=?",
            (task_id,),
        )
        _changed(database, [job_id for (job_id,) in stopped])
        for (job_id,) in database.execute(
            "SELECT job_id FROM coding_job_tokens WHERE task_id=? AND revoked_at IS NULL",
            (task_id,),
        ).fetchall():
            coding_job_tokens.revoke(database, job_id=job_id, now=now)


def stop_unfinished_in(database: sqlite3.Connection, session_id: str, *, now: float) -> list[Job]:
    """The chat's Stop: every job a run of this session launched that hasn't ended, its own turn
    completed or not, is dropped as `drop` drops a stopped task's (nothing told, tokens ended,
    shown stopped). Returns those jobs as they stood, oldest first; each owes its Stop where it
    runs (`stops_due`)."""
    with transaction(database):
        jobs = _jobs(
            database,
            "WHERE dropped=0 AND outcome IS NULL AND task_id IN "
            "(SELECT id FROM tasks WHERE session_id=?) ORDER BY started_at",
            (session_id,),
        )
        for job in jobs:
            _drop_one(database, job.job_id, now=now)
    _changed(database, [job.job_id for job in jobs])
    return jobs


def stopped(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    """The user's Stop came while the job's launch waited on where it runs, which may have started
    it: it is dropped as `stop_unfinished_in` drops a job, its Stop owed there."""
    with transaction(database):
        _drop_one(database, job_id, now=now)
    _changed(database, [job_id])


def stopped_on_its_card(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    """The user pressed Stop on the job's card, which shows them its end: an end it brings as
    stopped (now or later) is kept as told and wakes no run, and the turn that launched it stops
    waiting once nothing else it awaits is left. An end that came as done before the Stop landed is
    news."""
    with transaction(database):
        database.execute("UPDATE coding_jobs SET stopped_on_card=1 WHERE job_id=?", (job_id,))
        _told_if_stopped_on_card(database, job_id, now=now)


def _told_if_stopped_on_card(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    told = database.execute(
        "UPDATE coding_jobs SET outcome_told=1 WHERE job_id=? AND stopped_on_card=1 AND "
        f"{_untold()} AND json_extract(outcome,'$.state')='stopped'",
        (job_id,),
    ).rowcount
    row = database.execute("SELECT task_id FROM coding_jobs WHERE job_id=?", (job_id,)).fetchone()
    if not told or row is None or awaited(database, row[0]):
        return
    if database.execute(
        "UPDATE tasks SET status='completed',wait_reason=NULL,updated_at=? "
        "WHERE id=? AND status='waiting' AND wait_reason=?",
        (now, row[0], WAIT),
    ).rowcount:
        record_notice(database, row[0], now)


def _drop_one(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    database.execute("UPDATE coding_jobs SET dropped=1, state='stopped' WHERE job_id=?", (job_id,))
    coding_job_tokens.revoke(database, job_id=job_id, now=now)


def _observe(database: sqlite3.Connection, job_id: str, result: Result, *, now: float) -> bool:
    """Keep what the read shows; whether how the job stands changed."""
    changed = database.execute(
        "UPDATE coding_jobs SET state=? WHERE job_id=? AND dropped=0 AND outcome IS NULL "
        "AND state<>?",
        (result.state, job_id, result.state),
    ).rowcount
    if result.changes is not None:
        counted = json.dumps(_counts(result.changes))
        database.execute(
            "UPDATE coding_jobs SET changes=? WHERE job_id=? AND dropped=0 AND outcome IS NULL",
            (counted, job_id),
        )
    if not result.ended:
        coding_job_tokens.renew(database, job_ids=[job_id], now=now)
        return bool(changed)
    summary, error = said_at_the_end(database, job_id, result)
    outcome = {
        "state": result.state,
        "branch": result.branch,
        "commits": [list(commit) for commit in result.commits],
        "summary": redact(summary)[-SUMMARY_KEPT:],
        "error": redact(error) if error else None,
        "pr_url": result.pr_url,
        "not_pushed": result.not_pushed,
        "pushed_users_commits": result.pushed_users_commits,
        "transcript": result.transcript,
        "artifacts": [
            {"path": each.path, "kind": each.kind, "bytes": each.bytes} for each in result.artifacts
        ],
        "changes": _counts(result.changes) if result.changes else None,
    }
    database.execute(
        "UPDATE coding_jobs SET outcome=?, ended_at=? WHERE job_id=? AND dropped=0 "
        "AND outcome IS NULL",
        (json.dumps(outcome), now, job_id),
    )
    coding_job_tokens.revoke(database, job_id=job_id, now=now)
    _told_if_stopped_on_card(database, job_id, now=now)
    return bool(changed)


def _jobs(
    database: sqlite3.Connection, where: str, parameters: tuple[object, ...] | dict[str, object]
) -> list[Job]:
    rows = database.execute(
        "SELECT job_id,task_id,agent,place,repo,title,work_branch,started_at,outcome,"
        "tool_call_id,state,device_id,archived_at,deleted_at,changes,model,secret_names,runs,"
        f"run_by,unattended_runs,{_RUNS_AS},folder,"
        "(SELECT platform FROM devices WHERE id=coding_jobs.device_id) FROM coding_jobs "
        f"{where}",
        parameters,
    ).fetchall()
    jobs: list[Job] = []
    for row in rows:
        (job_id, task, agent, place, repo, title, branch, at, outcome, call, state, device) = row[
            :12
        ]
        archived, deleted, counted, model, secrets, runs, run_by, unattended, runs_as = row[12:21]
        jobs.append(
            Job(
                job_id,
                task,
                agent,
                place,
                repo,
                title,
                branch,
                at,
                from_kept(outcome),
                call,
                state,
                device,
                archived_at=archived,
                deleted_at=deleted,
                changes=changes_of(json.loads(counted)) if counted else None,
                model=model,
                secret_names=tuple(json.loads(secrets)) if secrets else (),
                runs=runs,
                run_by=run_by,
                unattended_runs=unattended,
                runs_as=runs_as,
                folder=row[21],
                platform=row[22],
            )
        )
    return jobs


def _counts(changes: Changes) -> dict[str, int]:
    return {"added": changes.added, "removed": changes.removed, "files": changes.files}
