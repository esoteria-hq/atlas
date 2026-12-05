"""Early wake: as a run begins, guess without a model call whether its work likely needs the cloud
computer (the browser, its files or a command) and, if so, start the machine's wake then, before
the first step asks for it. Atlas wakes it on a request
that needs it, so a question only email, calendar or another app answers never wakes it
(`docs/specs/2026-10-29-cloud-computer.md`, Early wake).

The guess reads the run's offered tools (no tool registered to run on the cloud computer
offered, no wake), the words of the user's own request or the routine's saved instructions, and
the chat's or the routine's earlier runs' steps and the coding jobs they launched there (a job on a
Mac never wakes it); never other people's
words (a wake-up's email), which could name any link. A request that asks about email or the
calendar wakes it only when its words plainly ask for the machine too (a sign-in, a download, the
terminal, a browser or website, opening an address), never for a site or link it merely names
("anything from stripe.com", "the link I sent"), and never for what the chat did before. The
guess is made as the run takes in the user's words (or a routine's opening), not again on each
later quantum of the same run. A wrong guess costs machine time and nothing else: the wake passes
the same pricing and hours gate as a step's, starts in the background, and the machine sleeps
again when idle as it always does. Each reason is a fixed label, never the user's words, because the
machine broker logs it."""

import re
import sqlite3
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from atlas.coding_agent_kinds import CLOUD_COMPUTER
from atlas.store import coding_jobs, routines, tasks
from atlas.store.run_kind import started_by_the_user
from atlas.tools.registry import ToolContext, device_of

LINK = "a link in the request"
SIGN_IN = "a sign-in in the request"
DOWNLOAD = "a download in the request"
COMMAND = "a command in the request"
BROWSING = "browsing in the request"
CHAT_USED = "the chat used the cloud computer"
ROUTINE_USED = "the routine's earlier runs used the cloud computer"

_DOMAIN = (
    r"(?<![@\w.-])(?:[a-z0-9-]+\.)+"
    r"(?:com|io|ai|org|net|co|app|dev|so|us|uk|de|in|gov|edu|xyz|me|info|biz)\b(?!@)"
)
_SITE = r"(?:web ?sites?|sites?|web ?pages?|pages?|homepage|links?|portal|url|dashboard)"
_BROWSE = r"\b(?:open|visit|browse|go to|navigate to|head to|look at|check|click)\b"

# First match wins, so a request that signs in to a portal reads as a sign-in, not as browsing.
_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (reason, re.compile(pattern, re.IGNORECASE))
    for reason, pattern in (
        (LINK, r"\bhttps?://\S|\bwww\.\S"),
        (SIGN_IN, r"\b(?:log ?in|sign ?in|login|sign ?up)\s+(?:to|into|on|at|for|with)\b"),
        (DOWNLOAD, r"\bdownload(?:s|ed|ing)?\b"),
        (
            COMMAND,
            r"`[^`\n]+`|\b(?:terminal|command line|shell)\b"
            r"|\brun\b[^.?!\n]{0,30}\b(?:scripts?|commands?|code|tests?|programs?)\b",
        ),
        (
            BROWSING,
            rf"{_BROWSE}[^.?!\n]{{0,40}}?(?:\b{_SITE}\b|{_DOMAIN})"
            r"|\b(?:browse|browsing|browser|website|web ?page|homepage)\b"
            r"|\b(?:screenshot|scrape|scraping)\b",
        ),
    )
)


# What still asks for the cloud computer in a request about email or the calendar, where naming a
# site, a link or a quoted phrase is just what to look for: first match wins, as in `_WORDS`.
_IN_AN_APPS_REQUEST: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (reason, re.compile(pattern, re.IGNORECASE))
    for reason, pattern in (
        (LINK, r"\b(?:open|visit|browse|go to|navigate to)\s+(?:https?://|www\.)\S"),
        (SIGN_IN, r"\b(?:log ?in|sign ?in|login|sign ?up)\s+(?:to|into|on|at|for|with)\b"),
        (DOWNLOAD, r"\bdownload(?:s|ed|ing)?\b"),
        (
            COMMAND,
            r"\b(?:terminal|command line|shell)\b"
            r"|\brun\b[^.?!\n]{0,30}\b(?:scripts?|commands?|code|tests?|programs?)\b",
        ),
        (
            BROWSING,
            r"\b(?:browse|browsing|browser|website|web ?page|homepage)\b"
            r"|\b(?:screenshot|scrape|scraping)\b",
        ),
    )
)

# A request about email or the calendar, which apps answer: only `_IN_AN_APPS_REQUEST` wakes the
# cloud computer for one, and what a chat or a routine did before never does.
_APPS_ONLY = re.compile(
    r"\b(?:e-?mails?|inbox|mail|mailbox|repl(?:y|ies|ied)|drafts?|calendar|meetings?|invites?"
    r"|schedule|availability|free (?:hour|slot|time))\b",
    re.IGNORECASE,
)


@runtime_checkable
class WakesSoon(Protocol):
    """A cloud computer that can start its wake ahead of a run's first step
    (`CloudComputer.wake_soon`)."""

    def wake_soon(self, reason: str, *, session_id: str) -> None: ...


def from_words(text: str) -> str | None:
    """Why `text`, a request, likely needs the cloud computer: a link, a sign-in, a download, a
    command or browsing; None when its words name none of them, or when it asks about email or
    the calendar and only names a site or link to look for there."""
    words = _IN_AN_APPS_REQUEST if _APPS_ONLY.search(text) else _WORDS
    return next((reason for reason, pattern in words if pattern.search(text)), None)


def reason(database: sqlite3.Connection, task: tasks.Task, offered: frozenset[str]) -> str | None:
    """Why `task`'s run likely needs the cloud computer, given the tools it is `offered`; None
    when it likely doesn't."""
    if not any(_on_computer(name) for name in offered):
        return None
    routine = routines.of_task(database, tasks.root(database, task).id)
    if routine is not None:
        return _guessed(
            routine.instruction,
            ROUTINE_USED,
            lambda: _routine_used(database, routine.id) or _coded_there(database, task.session_id),
        )
    if started_by_the_user(database, task):
        request = _latest_request(database, task.session_id)
        return _guessed(
            request,
            CHAT_USED,
            lambda: (
                _chat_used(database, task.session_id) or _coded_there(database, task.session_id)
            ),
        )
    return None


def begin(database: sqlite3.Connection, context: ToolContext, offered: frozenset[str]) -> None:
    """Start the cloud computer's wake in the background when the run's work likely needs it;
    returns at once and never raises for the guess (`CloudComputer.wake_soon`)."""
    computer = context.cloud_computer
    task = context.task
    if task is None or not isinstance(computer, WakesSoon):
        return
    if _taking_in_words(database, task.session_id) and (why := reason(database, task, offered)):
        computer.wake_soon(why, session_id=task.session_id)


def _guessed(request: str, used: str, used_before: Callable[[], bool]) -> str | None:
    """Why `request` likely needs the cloud computer: its own words first; then, unless it asks
    about email or the calendar, the earlier runs' steps (`used` when `used_before`)."""
    if why := from_words(request):
        return why
    if _APPS_ONLY.search(request):
        return None
    return used if used_before() else None


def _taking_in_words(database: sqlite3.Connection, session_id: str) -> bool:
    """Whether the run starts on words just written into its session (the user's, or a routine's
    opening): its newest message is one, not a step or answer of its own from an earlier quantum."""
    row = database.execute(
        "SELECT role FROM messages WHERE session_id=? AND active=1 ORDER BY id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    return row is not None and row[0] == "user"


def _on_computer(name: str) -> bool:
    return device_of(name) == "cloud computer"


def _chat_used(database: sqlite3.Connection, session_id: str) -> bool:
    """Whether the chat or any Subagent it started ran a step on the cloud computer."""
    rows = database.execute(
        "WITH RECURSIVE work(id,session_id) AS ("
        "SELECT id,session_id FROM tasks WHERE session_id=? UNION ALL "
        "SELECT t.id,t.session_id FROM tasks t JOIN work w ON t.parent_id=w.id) "
        "SELECT DISTINCT tool_name FROM messages "
        "WHERE role='tool' AND tool_name IS NOT NULL "
        "AND (session_id=? OR session_id IN (SELECT session_id FROM work))",
        (session_id, session_id),
    ).fetchall()
    return any(_on_computer(name) for (name,) in rows)


def _coded_there(database: sqlite3.Connection, session_id: str) -> bool:
    """Whether the chat (or the routine's runs) launched a coding job on the cloud computer: a job
    on a Mac never touched it."""
    return any(job.place == CLOUD_COMPUTER for job in coding_jobs.launched_in(database, session_id))


def _routine_used(database: sqlite3.Connection, routine_id: str) -> bool:
    """Whether an earlier routine run or any Subagent it started used the cloud computer."""
    rows = database.execute(
        "WITH RECURSIVE work(id,session_id) AS ("
        "SELECT t.id,t.session_id FROM tasks t JOIN routine_runs r ON r.task_id=t.id "
        "WHERE r.routine_id=? UNION ALL "
        "SELECT t.id,t.session_id FROM tasks t JOIN work w ON t.parent_id=w.id) "
        "SELECT DISTINCT m.tool_name FROM messages m JOIN work w ON w.session_id=m.session_id "
        "WHERE m.role='tool' AND m.tool_name IS NOT NULL",
        (routine_id,),
    ).fetchall()
    return any(_on_computer(name) for (name,) in rows)


def _latest_request(database: sqlite3.Connection, session_id: str) -> str:
    """The newest words the user sent in the session: Atlas's own lines carried into it left out."""
    row = database.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='user' AND active=1 "
        "AND NOT summary AND NOT COALESCE(json_extract(display_metadata,'$.from_atlas'),0) "
        "ORDER BY id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    return row[0] if row else ""
