"""The weekly skill review's records (`atlas.api.skill_review`): its job, the requests the user
made in the week before, and the skills it has saved or offered before."""

import json
import re
import sqlite3
from collections.abc import Collection
from contextlib import closing
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import jobs, traces
from atlas.store.approvals import JsonObject
from atlas.store.comebacks import text_sent, was_sent
from atlas.store.lifecycles import APPROVALS
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.sessions import shown as _shown
from atlas.tool_names import current_name

JOB = "skill.review"
UNDO_COOLDOWN_SECONDS = 14 * 86_400

type Where = Literal["chat", "compose", "card_discussion"]

_SHOWN = _shown("m")
_TRIVIAL_ACK = frozenset(
    {
        "thanks",
        "thank you",
        "ok",
        "okay",
        "got it",
        "great",
        "awesome",
        "sounds good",
        "perfect",
    }
)
_ACK_EDGE = " \t\r\n.!?,;:"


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

type Who = Literal["user", "atlas", "skill", "step"]


@dataclass(frozen=True)
class Moment:
    who: Who
    text: str
    failed: bool = False
    tool: str = ""
    arguments: str = ""


@dataclass(frozen=True)
class Request:
    """One session the user's own words started in the week: its `moments` in order and its runs'
    `marks` in `_MARKS`' order."""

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
        wrote a substantive follow-up after Atlas answered with the skill loaded."""
        loaded = answered = False
        for moment in self.moments:
            loaded = loaded or moment.who == "skill"
            answered = answered or (loaded and moment.who == "atlas")
            if answered and moment.who == "user" and not _is_trivial_ack(moment.text):
                return True
        return loaded and bool(self.marks)


def _is_trivial_ack(text: str) -> bool:
    normalized = " ".join(text.strip(_ACK_EDGE).lower().split())
    return not normalized or normalized in _TRIVIAL_ACK


def cut_off(database: sqlite3.Connection, *, now: float, error: str) -> None:
    """A run going is cut off, so it saves nothing it read before the forgetting."""
    jobs.cut_off_run(database, JOB, now=now, error=error)


def requests_since(
    database: sqlite3.Connection, since: float, discussions: Collection[str]
) -> list[Request]:
    """Every session the user's own words started with a message of theirs since `since`, oldest
    first, as it went; never Atlas's words carried into a chat."""
    marks = ",".join("?" * len(discussions))
    rows = database.execute(
        "WITH own AS ("
        " SELECT s.id, s.source, s.started_at, EXISTS (SELECT 1 FROM tasks t"
        f"  WHERE t.session_id = s.id AND t.parent_id IS NULL AND t.toolset IN ({marks}))"
        "  AS discussion"
        " FROM sessions s WHERE EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        "  AND t.parent_id IS NULL"
        f"  AND (t.trigger IN ('chat', 'compose') OR t.toolset IN ({marks}))))"
        " SELECT own.id, own.source, own.started_at, own.discussion, m.id, m.created_at,"
        " m.role, m.content, m.tool_name, m.tool_calls, m.tool_call_id, m.chat_display_metadata,"
        " step.summary, step.ok, step.failed_in_its_result"
        " FROM own JOIN messages m ON m.session_id = own.id"
        " LEFT JOIN trace_tool_calls step ON m.role = 'tool'"
        "  AND step.run_id IN (SELECT r.id FROM runs r WHERE r.session_id = own.id)"
        "  AND step.call_id = m.tool_call_id"
        " WHERE EXISTS (SELECT 1 FROM messages u WHERE u.session_id = own.id"
        "  AND u.role = 'user'"
        "  AND COALESCE(json_extract(u.display_metadata, '$.from_atlas'), 0) = 0"
        "  AND u.created_at >= ?)"
        f" AND {_SHOWN} AND ("
        "  (m.role = 'user' AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0)"
        "  OR m.role IN ('assistant', 'tool'))"
        " ORDER BY own.started_at, m.id",
        (*discussions, *discussions, since),
    )
    found: dict[str, tuple[float, Where, list[tuple[float, int, int, Moment]]]] = {}
    calls: dict[str, tuple[str, str]] = {}
    with closing(rows):
        for (
            session_id,
            source,
            started_at,
            discussion,
            message_id,
            created_at,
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
                moments.append((float(created_at), 0, int(message_id), moment))
    children = _child_sessions(database, list(found))
    _append_child_moments(database, children, found)
    session_to_root = {session_id: session_id for session_id in found} | children
    _append_card_press_failures(database, session_to_root, found)
    marked = _marks(database, session_to_root)
    return [
        Request(
            session_id,
            at,
            where,
            tuple(moment for _, _, _, moment in sorted(moments, key=lambda entry: entry[:3])),
            marked.get(session_id, ()),
        )
        for session_id, (at, where, moments) in found.items()
        if any(moment.who == "user" for _, _, _, moment in moments)
    ]


def _child_sessions(database: sqlite3.Connection, root_sessions: list[str]) -> dict[str, str]:
    if not root_sessions:
        return {}
    places = ",".join("?" * len(root_sessions))
    rows = database.execute(
        "WITH RECURSIVE tree(root_session_id, task_id, session_id) AS ("
        f" SELECT t.session_id, t.id, t.session_id FROM tasks t"
        f"  WHERE t.session_id IN ({places}) AND t.parent_id IS NULL"
        " UNION"
        " SELECT tree.root_session_id, child.id, child.session_id FROM tasks child"
        "  JOIN tree ON child.parent_id = tree.task_id)"
        " SELECT DISTINCT root_session_id, session_id FROM tree"
        " WHERE session_id != root_session_id",
        root_sessions,
    ).fetchall()
    return {str(child_session): str(root_session) for root_session, child_session in rows}


def _append_child_moments(
    database: sqlite3.Connection,
    children: dict[str, str],
    found: dict[str, tuple[float, Where, list[tuple[float, int, int, Moment]]]],
) -> None:
    if not children:
        return
    places = ",".join("?" * len(children))
    rows = database.execute(
        "SELECT m.session_id, m.id, m.created_at, m.role, m.content, m.tool_name, m.tool_calls,"
        " m.tool_call_id, step.summary, step.ok, step.failed_in_its_result"
        " FROM messages m"
        " LEFT JOIN trace_tool_calls step ON m.role = 'tool'"
        "  AND step.run_id IN (SELECT r.id FROM runs r WHERE r.session_id = m.session_id)"
        "  AND step.call_id = m.tool_call_id"
        f" WHERE m.session_id IN ({places}) AND {_SHOWN} AND m.role IN ('assistant', 'tool')"
        " ORDER BY m.id",
        list(children),
    )
    calls: dict[str, tuple[str, str]] = {}
    with closing(rows):
        for (
            child_session,
            message_id,
            created_at,
            role,
            content,
            tool_name,
            tool_calls,
            call_id,
            summary,
            ok,
            failed_inside,
        ) in rows:
            if role == "assistant":
                for call in json.loads(tool_calls or "[]"):
                    calls[str(call.get("call_id"))] = (
                        str(call.get("name") or ""),
                        str(call.get("arguments") or ""),
                    )
                continue
            tool = current_name(str(tool_name or ""))
            root_session = children[str(child_session)]
            _, _, moments = found[root_session]
            if tool == "Skill":
                name = _loaded(str(content))
                if name:
                    moments.append((float(created_at), 0, int(message_id), Moment("skill", name)))
                continue
            if tool == SEND_TO_USER:
                continue
            failed = ok == 0 or bool(failed_inside)
            if not failed:
                continue
            called, arguments = calls.get(str(call_id), (tool, ""))
            said = summary or _error_of(str(content))
            moments.append(
                (
                    float(created_at),
                    0,
                    int(message_id),
                    Moment("step", str(said), failed=True, tool=called, arguments=arguments),
                )
            )


def _append_card_press_failures(
    database: sqlite3.Connection,
    session_to_root: dict[str, str],
    found: dict[str, tuple[float, Where, list[tuple[float, int, int, Moment]]]],
) -> None:
    if not session_to_root:
        return
    places = ",".join("?" * len(session_to_root))
    rows = database.execute(
        "SELECT r.session_id, tc.name, tc.arguments, tc.output, tc.summary, tc.ended_at, tc.rowid"
        " FROM trace_tool_calls tc"
        " JOIN runs r ON r.id = tc.run_id"
        f" WHERE r.session_id IN ({places})"
        "  AND (tc.call_id LIKE ? OR tc.call_id LIKE 'card_press:%')"
        "  AND (tc.ok = 0 OR tc.failed_in_its_result != 0)"
        "  AND (CASE WHEN json_valid(tc.output)"
        "   THEN COALESCE(json_extract(tc.output, '$.ran'), 1) ELSE 1 END) != 0"
        "  AND NOT EXISTS (SELECT 1 FROM messages m"
        "   WHERE m.session_id = r.session_id AND m.role = 'tool' AND m.tool_call_id = tc.call_id)"
        " ORDER BY tc.ended_at, tc.rowid",
        (*session_to_root, f"{traces.CARD_PRESS}%"),
    )
    with closing(rows):
        for session_id, name, arguments, output, summary, ended_at, rowid in rows:
            root_session = session_to_root[str(session_id)]
            _, _, moments = found[root_session]
            said = str(summary or "").strip() or _error_of(str(output or ""))
            moments.append(
                (
                    float(ended_at),
                    1,
                    int(rowid),
                    Moment(
                        "step",
                        said,
                        failed=True,
                        tool=current_name(str(name or "")),
                        arguments=str(arguments or ""),
                    ),
                )
            )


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
    try:
        parsed: object = json.loads(result)
    except ValueError:
        return result.strip()
    if isinstance(parsed, dict):
        data = cast(dict[str, object], parsed)
        for key in ("error", "problem"):
            detail = data.get(key)
            if isinstance(detail, str) and detail.strip():
                return detail.strip()
    return result.strip()


def _marks(
    database: sqlite3.Connection, session_to_root: dict[str, str]
) -> dict[str, tuple[Mark, ...]]:
    if not session_to_root:
        return {}
    places = ",".join("?" * len(session_to_root))
    rows = database.execute(
        "SELECT r.session_id, r.ending, k.name, k.value FROM runs r"
        " LEFT JOIN run_marks k ON k.run_id = r.id"
        f" WHERE r.session_id IN ({places})",
        list(session_to_root),
    ).fetchall()
    raised: dict[str, set[str]] = {}
    for session_id, ending, name, value in rows:
        root_session = session_to_root[str(session_id)]
        found = raised.setdefault(root_session, set())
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
    try:
        result: object = json.loads(content)
    except ValueError:
        return None
    if isinstance(result, dict) and "version" in result and "name" in result:
        return str(result["name"])  # pyright: ignore[reportUnknownArgumentType] - isinstance narrows an `object` to dict[Unknown, Unknown]
    return None


def offered(database: sqlite3.Connection, *, now: float | None = None) -> set[tuple[str, str]]:
    """What the review already saved or offered, as (action, name): a new skill's name unless its
    save failed past the cooldown, and an update while a card made before waits, after the user
    dismissed one, or while an undo cooldown holds; an update that stays can come again later."""
    if now is None:
        rows = database.execute(
            "SELECT json_extract(payload, '$.action'), json_extract(payload, '$.name')"
            " FROM approvals"
            " WHERE kind = 'skill.save' AND ("
            "  (json_extract(payload, '$.action') = 'save' AND status != 'failed')"
            f"  OR status IN {APPROVALS.sql('in_play_or_dismissed')}"
            "  OR json_extract(outcome, '$.undone_at') IS NOT NULL)"
        )
    else:
        cutoff = now - UNDO_COOLDOWN_SECONDS
        rows = database.execute(
            "SELECT json_extract(payload, '$.action'), json_extract(payload, '$.name')"
            " FROM approvals"
            " WHERE kind = 'skill.save' AND ("
            "  (json_extract(payload, '$.action') = 'save'"
            "   AND (status != 'failed' OR COALESCE(decided_at, created_at) > ?))"
            f"  OR status IN {APPROVALS.sql('in_play_or_dismissed')}"
            "  OR (json_extract(outcome, '$.undone_at') IS NOT NULL"
            "   AND CAST(json_extract(outcome, '$.undone_at') AS REAL) > ?))",
            (cutoff, cutoff),
        )
    return {(str(action), str(name)) for action, name in rows if name}


def shown_name(name: str) -> str:
    """A skill's name as the user reads it: "renewal-account-summary" is "Renewal account
    summary"; a name already in words keeps its hyphens."""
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
