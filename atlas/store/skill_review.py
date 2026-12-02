"""The weekly skill review's records (`atlas.api.skill_review`): its job (`skill.review`, weekly,
which the engine runs), the requests the user made in the week before, each as it went
(the user's words, Atlas's messages, the skills it loaded, its steps and what went wrong in its
runs), and the skills it has saved or offered before, so a new skill comes once and an update
the user dismissed or undid doesn't come again."""

import json
import re
import sqlite3
from collections.abc import Collection
from contextlib import closing
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.approvals import JsonObject
from atlas.store.comebacks import text_sent, was_sent
from atlas.store.lifecycles import APPROVALS
from atlas.store.question_steps import SEND_TO_USER
from atlas.tool_names import current_name

# The review's job: a built-in one, its id its kind.
JOB = "skill.review"

# Where the user asked: their chat, Compose, or their discussion of one of Atlas's cards.
type Where = Literal["chat", "compose", "card_discussion"]

# A message is read when it is shown in its session: not edited away, compression's summaries
# aside (`sessions.SHOWN`).
_SHOWN = "((m.active = 1 OR m.compacted = 1) AND m.summary = 0)"


# What went wrong in a request's runs: the user's thumbs down on a reply, a run that failed or
# crashed, or a flag its Trace raised as it ended (`run_marks.Flag`).
type Mark = Literal[
    "thumbs_down",
    "failed",
    "model_error",
    "tool_failure",
    "stopped",
    "corrected",
    "stalled",
    "budget",
    "length",
]
_MARKS: tuple[Mark, ...] = (
    "thumbs_down",
    "corrected",
    "stopped",
    "tool_failure",
    "failed",
    "model_error",
    "stalled",
    "budget",
    "length",
)

# Who a moment of a request is: the user's words, a message Atlas sent them, a skill Atlas loaded,
# or a step Atlas took.
type Who = Literal["user", "atlas", "skill", "step"]


@dataclass(frozen=True)
class Moment:
    """One moment of a request, in order: `text` is the user's words, Atlas's message or the
    skill's name; for a step, what its result said (its Trace's summary, "" without one), with
    the call it was (`tool` and its `arguments` as the model sent them) and whether it `failed`."""

    who: Who
    text: str
    failed: bool = False
    tool: str = ""
    arguments: str = ""


@dataclass(frozen=True)
class Request:
    """One session the user's own words started in the week: when it began, where, what happened
    in it in order (`moments`) and what went wrong in its runs (`marks`, in `_MARKS`' order)."""

    session_id: str
    at: float
    where: Where
    moments: tuple[Moment, ...]
    marks: tuple[Mark, ...] = ()

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(moment.text for moment in self.moments if moment.who == "user")

    @property
    def skills(self) -> tuple[str, ...]:
        """Each skill Atlas loaded, once, in order."""
        return tuple(dict.fromkeys(m.text for m in self.moments if m.who == "skill"))

    @property
    def fell_short(self) -> bool:
        """A skill was loaded and the work it led to went wrong: a run was marked, or the user
        wrote again after Atlas had answered with the skill loaded (a correction, or a new ask the
        review tells apart)."""
        loaded = answered = False
        for moment in self.moments:
            loaded = loaded or moment.who == "skill"
            answered = answered or (loaded and moment.who == "atlas")
            if answered and moment.who == "user":
                return True
        return loaded and bool(self.marks)


def requests_since(
    database: sqlite3.Connection, since: float, discussions: Collection[str]
) -> list[Request]:
    """Every session the user's own words started (a root task their chat or Compose began, or
    their discussion of a card, told by its toolset among `discussions`) with a message of theirs
    since `since`, oldest first, as it went: their words in it, never Atlas's carried into a chat;
    each message Atlas sent them; each skill Atlas loaded; and each other step it took, as its
    call and what its Trace says its result was, failed or not. With the marks its runs carry."""
    marks = ",".join("?" * len(discussions))
    rows = database.execute(
        "WITH own AS ("
        " SELECT s.id, s.source, s.started_at, EXISTS (SELECT 1 FROM tasks t"
        f"  WHERE t.session_id = s.id AND t.parent_id IS NULL AND t.toolset IN ({marks}))"
        "  AS discussion"
        " FROM sessions s WHERE EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        "  AND t.parent_id IS NULL"
        f"  AND (t.trigger IN ('chat', 'compose') OR t.toolset IN ({marks}))))"
        " SELECT own.id, own.source, own.started_at, own.discussion, m.role, m.content,"
        " m.tool_name, m.tool_calls, m.tool_call_id, m.chat_display_metadata,"
        " step.summary, step.ok, step.failed_in_its_result"
        " FROM own JOIN messages m ON m.session_id = own.id"
        " LEFT JOIN trace_tool_calls step ON m.role = 'tool'"
        "  AND step.run_id IN (SELECT r.id FROM runs r WHERE r.session_id = own.id)"
        "  AND step.call_id = m.tool_call_id"
        " WHERE EXISTS (SELECT 1 FROM messages u WHERE u.session_id = own.id"
        "  AND u.role = 'user' AND u.created_at >= ?)"
        f" AND {_SHOWN} AND ("
        "  (m.role = 'user' AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0)"
        "  OR m.role IN ('assistant', 'tool'))"
        " ORDER BY own.started_at, m.id",
        (*discussions, *discussions, since),
    )
    found: dict[str, tuple[float, Where, list[Moment]]] = {}
    calls: dict[str, tuple[str, str]] = {}
    with closing(rows):
        for (
            session_id,
            source,
            started_at,
            discussion,
            role,
            content,
            tool_name,
            tool_calls,
            call_id,
            shown,
            summary,
            ok,
            failed_inside,
        ) in rows:
            where: Where = (
                "card_discussion" if discussion else "compose" if source == "compose" else "chat"
            )
            _, _, moments = found.setdefault(str(session_id), (float(started_at), where, []))
            moment = _moment(
                str(role),
                str(content),
                current_name(str(tool_name or "")),
                tool_calls,
                call_id,
                shown,
                calls,
                (summary, ok, failed_inside),
            )
            if moment is not None:
                moments.append(moment)
    marked = _marks(database, list(found))
    return [
        Request(session_id, at, where, tuple(moments), marked.get(session_id, ()))
        for session_id, (at, where, moments) in found.items()
        if any(moment.who == "user" for moment in moments)
    ]


def _moment(
    role: str,
    content: str,
    tool: str,
    tool_calls: str | None,
    call_id: str | None,
    shown: str | None,
    calls: dict[str, tuple[str, str]],
    step: tuple[str | None, int | None, int | None],
) -> Moment | None:
    """The moment one stored message is, or None: an assistant message is a moment only when its
    words were sent for it; it hands its calls, as (name, arguments) by call id, to `calls`, for
    their results to read."""
    if role == "user":
        return Moment("user", content)
    if role == "assistant":
        for call in json.loads(tool_calls or "[]"):
            calls[str(call.get("call_id"))] = (
                str(call.get("name") or ""),
                str(call.get("arguments") or ""),
            )
        sent = json.loads(shown or "{}").get("sent")
        return Moment("atlas", content.strip()) if sent and content.strip() else None
    called, arguments = calls.get(str(call_id), (tool, ""))
    if tool == SEND_TO_USER:
        words = text_sent(arguments) if was_sent(content) else ""
        return Moment("atlas", words) if words else None
    if tool == "Skill":
        name = _loaded(content)
        return Moment("skill", name) if name else None
    summary, ok, failed_inside = step
    failed = ok == 0 or bool(failed_inside)
    said = summary or (_error_of(content) if failed else "")
    return Moment("step", said, failed=failed, tool=called, arguments=arguments)


def _error_of(result: str) -> str:
    """What a failed step's result says went wrong: its `error`, else the result itself."""
    try:
        parsed: object = json.loads(result)
    except ValueError:
        return result.strip()
    if isinstance(parsed, dict):
        error = cast(dict[str, object], parsed).get("error")
        if isinstance(error, str) and error.strip():
            return error.strip()
    return result.strip()


def _marks(database: sqlite3.Connection, session_ids: list[str]) -> dict[str, tuple[Mark, ...]]:
    """What went wrong in each session's runs, each mark once, in `_MARKS`' order."""
    if not session_ids:
        return {}
    places = ",".join("?" * len(session_ids))
    rows = database.execute(
        "SELECT r.session_id, r.ending, k.name, k.value FROM runs r"
        " LEFT JOIN run_marks k ON k.run_id = r.id"
        f" WHERE r.session_id IN ({places})",
        session_ids,
    ).fetchall()
    raised: dict[str, set[str]] = {}
    for session_id, ending, name, value in rows:
        found = raised.setdefault(str(session_id), set())
        if ending in ("failed", "crashed"):
            found.add("failed")
        if name == "thumbs" and value == 0:
            found.add("thumbs_down")
        elif name in _MARKS:
            found.add(str(name))
    return {
        session_id: tuple(mark for mark in _MARKS if mark in found)
        for session_id, found in raised.items()
    }


def _loaded(content: str) -> str | None:
    """The skill a Skill result loaded; None for a search or an error."""
    try:
        result: object = json.loads(content)
    except ValueError:
        return None
    if isinstance(result, dict) and "version" in result and "name" in result:
        return str(result["name"])  # pyright: ignore[reportUnknownArgumentType] - isinstance narrows an `object` to dict[Unknown, Unknown]
    return None


def offered(database: sqlite3.Connection) -> set[tuple[str, str]]:
    """What the review already saved or offered, as (action, name): a new skill's name whatever
    became of it, and an update while a card made before waits, after the user dismissed one or
    after they undid it; an update that stays can come again later."""
    rows = database.execute(
        "SELECT json_extract(payload, '$.action'), json_extract(payload, '$.name') FROM approvals"
        " WHERE kind = 'skill.save' AND (json_extract(payload, '$.action') = 'save'"
        f"  OR status IN {APPROVALS.sql('in_play_or_dismissed')}"
        "  OR json_extract(outcome, '$.undone_at') IS NOT NULL)"
    )
    return {(str(action), str(name)) for action, name in rows if name}


def shown_name(name: str) -> str:
    """A skill's name as the user reads it: "renewal-account-summary" is "Renewal account
    summary", and a name already in words keeps its hyphens ("Renewal one-pager"). An id's
    hyphens can't tell a hyphen from a space, so "renewal-one-pager" reads "Renewal one pager"."""
    words = name.strip()
    if " " not in words:
        words = words.replace("-", " ")
    return words[:1].upper() + words[1:]


# The app never shows skills
# (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md).
_SKILL_WORDS = re.compile(r"\b(?:skill|recipe)s?\b", re.IGNORECASE)


def said_plainly(words: str) -> str | None:
    """Words the review wrote for the user, unless they name skills."""
    return words if words and not _SKILL_WORDS.search(words) else None


def called(payload: JsonObject) -> str:
    """The job a skill the review saved does, as the user calls it: the review's own words
    ("Renewal one-pager"), else the skill's name read plainly, which loses a hyphen."""
    own = said_plainly(str(payload.get("called") or "").strip())
    return own or shown_name(str(payload.get("name") or ""))


def undone_said(payload: JsonObject) -> str:
    """What is true once the user's Undo took: a new skill forgotten, an update put back."""
    if payload.get("replaced") is None:
        return f"Atlas forgot how to do “{called(payload)}”."
    return f"Atlas does “{called(payload)}” as it did before."
