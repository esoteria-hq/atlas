"""The Trail's decided cards: each card that went out, failed or may have gone, worded for What
Atlas did from its executed payload."""

import json
import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import assert_never, cast

from atlas.card_kinds import CardKind, facts
from atlas.store import card_worth, month_worth, rolodex_people, sends_not_made_again
from atlas.store.approvals import JsonObject
from atlas.store.calendar_yes_words import calendar_yes_word_of
from atlas.store.card_recipients import keeps_with_atlas, reach, recipients, website_host
from atlas.store.requested_actions import Allowed
from atlas.store.review_visibility import SAVED_BY_ATLAS
from atlas.store.rolodex_top_block import TopBlockProblem, is_page_path, parse_top_block
from atlas.store.skill_review import called, said_plainly, undone_said
from atlas.store.trail import (
    By,
    Entry,
    Placed,
    Sent,
    Undo,
    atlas_tasks,
    link_of_session,
    links,
    root_sessions,
    routine_tasks,
    session_sources,
)

CARD = "card:"


def placed_cards(database: sqlite3.Connection) -> list[Placed]:
    """Where each of `decided_cards` stands."""
    rows = database.execute(
        "SELECT COALESCE(a.decided_at, a.created_at), a.id,"
        " a.status = 'sent' AND a.decided_by IS NULL"
        "  AND EXISTS(SELECT 1 FROM requested_actions WHERE action_id = a.id)"
        " FROM approvals a JOIN sessions s ON s.id = a.session_id"
        f" WHERE {month_worth.DECIDED}",
        month_worth.DECIDED_PARAMS,
    )
    return [
        Placed(
            live=False,
            at=at,
            id=CARD + str(card),
            kind="did",
            may_have_gone_without_card=bool(alone),
        )
        for at, card, alone in rows
    ]


@dataclass(frozen=True)
class WentOut:
    """A card that went out in the user's name, when, and on whose say-so."""

    at: float
    id: str
    by: By


def went_out(database: sqlite3.Connection, start: float, end: float) -> list[WentOut]:
    """Each of `decided_cards` that went `out` from `start` up to `end`."""
    rows = database.execute(
        "SELECT a.id, a.session_id, a.kind, a.payload, COALESCE(a.decided_at, a.created_at) AS at,"
        f" {_TASK}, a.account, r.action_id IS NOT NULL, r.allowed_by, r.allowed_rule, a.decided_by"
        " FROM approvals a JOIN sessions s ON s.id = a.session_id"
        " LEFT JOIN requested_actions r ON r.action_id = a.id"
        f" WHERE a.status = 'sent' AND at >= ? AND at < ? AND {month_worth.DECIDED}",
        (start, end, *month_worth.DECIDED_PARAMS),
    ).fetchall()
    # A card the user decided went on their own yes, whatever its task.
    unsaid = [row for row in rows if row[-1] is None]
    ran_for = _ran_for(database, [(row[1], row[5]) for row in unsaid])
    found: list[WentOut] = []
    for card_id, session_id, kind, stored, at, task_id, account, requested, *said in rows:
        allowed_by, rule, decided_by = said
        payload = json.loads(stored)
        if not _went_out(kind, payload, str(account)):
            continue
        by = _by(
            ran_for.routine(task_id, session_id),
            Allowed(allowed_by or "asked", rule) if requested and decided_by is None else None,
            decided_by,
            account=str(account),
            own=str(task_id) in ran_for.own,
        )
        found.append(WentOut(at, CARD + str(card_id), by))
    return found


# The task a card's work belongs to, over the approvals row `a`.
_TASK = (
    "COALESCE((SELECT task_id FROM action_reviews WHERE card_id = a.id),"
    " (SELECT task_id FROM requested_actions WHERE action_id = a.id))"
)


@dataclass(frozen=True)
class _RanFor:
    """What the work behind some cards ran for: a routine, by task and by session, or Atlas's own
    work."""

    routines: dict[str, tuple[str, str]]
    by_session: dict[str, tuple[str, str]]
    own: set[str]

    def routine(self, task_id: object, session_id: str) -> tuple[str, str] | None:
        found = self.routines.get(str(task_id)) if task_id else None
        return found or self.by_session.get(session_id)


def _ran_for(database: sqlite3.Connection, cards: Sequence[tuple[str, str | None]]) -> _RanFor:
    """`cards`: each card's session and task."""
    if not cards:
        return _RanFor({}, {}, set())
    tasks = {str(task) for _, task in cards if task}
    in_sessions = database.execute(
        "SELECT id, session_id FROM tasks WHERE session_id IN (SELECT value FROM json_each(?))"
        " ORDER BY rowid",
        (json.dumps(sorted({session for session, _ in cards})),),
    ).fetchall()
    routines = routine_tasks(database, {*tasks, *(str(task) for task, _ in in_sessions)})
    return _RanFor(
        routines,
        {
            str(session): routines[str(task)]
            for task, session in in_sessions
            if str(task) in routines
        },
        atlas_tasks(database, tasks),
    )


def decided_cards(
    database: sqlite3.Connection, card_ids: Collection[str] | None = None
) -> list[Entry]:
    """Each card that was sent, failed or may have gone, as of when it was decided; only those of
    `card_ids` when given."""
    among = "" if card_ids is None else " AND a.id IN (SELECT value FROM json_each(?))"
    rows = database.execute(
        "SELECT a.id, a.session_id, a.kind, a.payload, a.summary, a.status, a.problem,"
        f" COALESCE(a.decided_at, a.created_at), s.source, {_TASK}, a.account,"
        " EXISTS(SELECT 1 FROM requested_actions WHERE action_id=a.id),"
        f" r.allowed_by, r.allowed_rule, a.decided_by, {month_worth.ANSWERED},"
        f" {sends_not_made_again.times('a.id')}, a.outcome, a.area"
        " FROM approvals a JOIN sessions s ON s.id = a.session_id"
        " LEFT JOIN requested_actions r ON r.action_id = a.id"
        f" WHERE {month_worth.DECIDED}{among}",
        (*month_worth.DECIDED_PARAMS, *(() if card_ids is None else (json.dumps([*card_ids]),))),
    ).fetchall()
    if not rows:
        return []
    ran_for = _ran_for(database, [(row[1], row[9]) for row in rows])
    roots = root_sessions(database, {str(row[9]) for row in rows if row[9]})
    sources = session_sources(database, set(roots.values()))
    worths = card_worth.worth_of_cards(database, [str(row[0]) for row in rows])
    pages = links(database)
    names = rolodex_people.names_of(
        each
        for _, _, kind, payload, *_, account, _, _, _, _, _, _, _, _ in rows
        for each in recipients(kind, json.loads(payload), str(account))
    )
    entries: list[Entry] = []
    for card_id, session_id, kind, stored, summary, status, problem, at, *where in rows:
        source, task_id, account, requested, allowed_by, rule, decided_by, answered, *rest = where
        again, outcome, area = rest
        payload = json.loads(stored)
        kept = keeps_with_atlas(kind, payload)
        decided = decided_by is not None or not requested
        routine = ran_for.routine(task_id, session_id)
        went = status == "sent"
        reached = _sent(kind, payload, str(account), names)
        worth = worths.get(card_id) if went and not kept else None
        out = went and _went_out(kind, payload, str(account))
        undo = _undo(kind, payload, went, outcome)
        text = _text(kind, payload, reached, summary, went)
        link_session = roots.get(str(task_id), str(session_id)) if task_id else str(session_id)
        entries.append(
            Entry(
                id=CARD + str(card_id),
                kind="did",
                at=at,
                text=f"Undone: {text[:1].lower()}{text[1:]}" if undo == "undone" else text,
                detail=undone_said(payload)
                if undo == "undone"
                else (_words(kind, payload).about(payload) or _not_sent_again(again))
                if went
                else _why(status, problem),
                origin=facts(kind).trail_origin,
                link=link_of_session(pages, sources.get(link_session, source), link_session),
                out=out,
                by=By("own")
                if _saved_by_atlas(kind, payload)
                else _by(
                    routine,
                    None if decided else Allowed(allowed_by or "asked", rule),
                    decided_by,
                    account=str(account),
                    own=str(task_id) in ran_for.own,
                ),
                worth=worth,
                answer=bool(answered),
                worth_shown=not kept,
                done=went and kept,
                changed=_words(kind, payload).changed(payload) if went else (),
                sent=reached if reached.to or reached.subject or reached.body else None,
                went_without_card=out and not decided,
                yes=_words(kind, payload).yes(payload),
                task_id=str(task_id) if task_id else None,
                undo=undo,
                session_id=link_session,
                area=area,
            )
        )
    return entries


def _went_out(kind: CardKind, payload: JsonObject, account: str) -> bool:
    """Whether a card that went reached anyone or anything but the user's own things: an invite to
    nobody else is only on their calendar."""
    if facts(kind).stays_with_the_user or keeps_with_atlas(kind, payload):
        return False
    return kind != "calendar.change" or bool(recipients(kind, payload, account))


def _saved_by_atlas(kind: CardKind, payload: JsonObject) -> bool:
    return kind == "skill.save" and payload.get(SAVED_BY_ATLAS) is True


def _undo(kind: CardKind, payload: JsonObject, went: bool, outcome: str | None) -> Undo | None:
    if not (went and _saved_by_atlas(kind, payload)):
        return None
    undone = outcome is not None and json.loads(outcome).get("undone_at") is not None
    return "undone" if undone else "offered"


def _by(
    routine: tuple[str, str] | None,
    allowed: Allowed | None,
    decided_by: str | None,
    *,
    account: str,
    own: bool,
) -> By:
    if allowed is not None:
        if allowed.by == "rule":
            return By("rule", allowed.rule)
        if allowed.by == "always_allow":
            return By("always_allow", account)
        if allowed.by == "auto_review":
            return By("auto_review") if own or routine else By("asked")
        if allowed.by == "allowed_once":
            return By("allowed_once")
        if own:
            return By("own")
    if routine and decided_by is None:
        return By("routine", routine[1])
    if allowed is not None:
        return By("asked")
    if decided_by == "spoken":
        return By("spoken")
    return By("typed") if decided_by == "typed" else By("yes")


def _not_sent_again(times: int) -> str | None:
    if not times:
        return None
    if times == 1:
        return "Atlas didn't send it again later."
    return f"Atlas didn't send it again later ({times} times)."


DIDNT_GO = "Didn't go"


def _why(status: str, problem: str | None) -> str:
    if status == "failed":
        return f"{DIDNT_GO}: {problem}" if problem else DIDNT_GO
    return problem or "Atlas can't tell whether it went"


_ANSWERED = {"accepted": "Accepted", "declined": "Declined", "tentative": "Said maybe to"}
_MOVED = {"create": "Booked", "update": "Moved", "cancel": "Cancelled"}


def _meeting_verb(payload: JsonObject) -> str:
    action = str(payload.get("action", ""))
    if action == "respond":
        return _ANSWERED.get(str(payload.get("response", "")), "Answered the invite to")
    if action == "cancel" and payload.get("declines") is True:
        return "Declined"
    return _MOVED.get(action, "Booked")


def _meeting_yes(payload: JsonObject) -> str | None:
    try:
        return calendar_yes_word_of(payload)
    except KeyError:
        return None


@dataclass(frozen=True, kw_only=True)
class _Words:
    went: Callable[[JsonObject, Sent], str] | None = None
    done: Callable[[str], str] | None = None
    not_went: Callable[[JsonObject], str] | None = None
    about: Callable[[JsonObject], str | None] = lambda _payload: None
    said: Callable[[JsonObject], tuple[str | None, str]] = lambda _payload: (None, "")
    yes: Callable[[JsonObject], str | None] = lambda _payload: None
    changed: Callable[[JsonObject], tuple[str, ...]] = lambda _payload: ()


def _titled(payload: JsonObject) -> str | None:
    return str(payload.get("title") or "") or None


def _event_said(payload: JsonObject) -> tuple[str | None, str]:
    when = f"{payload.get('start', '')} to {payload.get('end', '')}"
    about = "\n\n".join(part for part in (when, _text_of(payload, "description")) if part)
    return _titled(payload), about


def _changes_said(payload: JsonObject) -> tuple[str | None, str]:
    changes = cast(list[JsonObject], payload.get("changes") or [])
    said = [f"{c.get('label', '')}: {c.get('old') or '—'} → {c.get('new', '')}" for c in changes]
    note = _text_of(payload, "note")
    return None, "\n".join([*said, *([f"Note: {note}"] if note else [])])


def _fields_said(payload: JsonObject) -> tuple[str | None, str]:
    fields = cast(list[JsonObject], payload.get("fields") or [])
    return _titled(payload), "\n".join(
        f"{f.get('label', '')}: {f.get('value', '')}" for f in fields
    )


def _emailed(_payload: JsonObject, sent: Sent) -> str:
    who = _who(list(sent.to))
    return f"Emailed {who}: {sent.subject}" if sent.subject else f"Emailed {who}"


_EMAIL = _Words(
    went=_emailed,
    said=lambda payload: (str(payload.get("subject") or "") or None, _text_of(payload, "body")),
)
_MEETING = _Words(
    went=lambda payload, _sent: f"{_meeting_verb(payload)} “{payload.get('title', '')}”",
    said=_event_said,
    yes=_meeting_yes,
)
_SLACK = _Words(
    went=lambda _payload, sent: f"Messaged {_who(list(sent.to))} in Slack",
    said=lambda payload: (None, _text_of(payload, "text")),
)
_TEXT = _Words(
    went=lambda _payload, sent: f"Texted {_who(list(sent.to))}",
    said=lambda payload: (None, _text_of(payload, "text")),
)
_CRM = _Words(
    went=lambda payload, _sent: (
        f"Updated {payload.get('name', '')} in {payload.get('crm', 'your CRM')}"
    ),
    said=_changes_said,
)
_NOTE = _Words(
    went=lambda payload, _sent: f"Added to your note “{payload.get('title', '')}”",
    said=lambda payload: (_titled(payload), _text_of(payload, "text")),
)
_WEBSITE = _Words(
    went=lambda payload, _sent: f"Sent the form on {payload.get('title') or website_host(payload)}",
    said=_fields_said,
)
_SUMMARY = _Words()
_DONE = {"Delete": "Deleted", "Forget": "Forgot"}


def _rolodex_done(summary: str) -> str:
    verb, _, rest = summary.partition(" ")
    return f"{_DONE[verb]} {rest}" if verb in _DONE else summary


def _rolodex_changed(payload: JsonObject) -> tuple[str, ...]:
    arguments = payload.get("arguments")
    files = cast(JsonObject, arguments).get("files") if isinstance(arguments, dict) else None
    named: list[str] = []
    for each in cast(list[object], files) if isinstance(files, list) else []:
        file = cast(JsonObject, each) if isinstance(each, dict) else {}
        path, text = str(file.get("path") or ""), file.get("text")
        if not isinstance(text, str) or not is_page_path(path):
            continue
        try:
            named.append(parse_top_block(text, path).name)
        except TopBlockProblem:
            named.append(path)
    return tuple(dict.fromkeys(named))


_ROLODEX = _Words(done=_rolodex_done, changed=_rolodex_changed)
# Never says "skill": docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md
_LEARNED = {"save": ("Learned", "Couldn't learn"), "update": ("Improved", "Couldn't improve")}


def _learned(payload: JsonObject, went: bool) -> str:
    did, didnt = _LEARNED["update" if payload.get("action") == "update" else "save"]
    return f"{did if went else didnt} how to do “{called(payload)}”"


_SKILL = _Words(
    went=lambda payload, _sent: _learned(payload, True),
    not_went=lambda payload: _learned(payload, False),
    about=lambda payload: said_plainly(_text_of(payload, "why")),
)


def _offer_went(payload: JsonObject, _sent: Sent) -> str:
    if payload.get("changes") == "level":
        return f"Set what Atlas brings you to {payload.get('change', '')}"
    where = {
        "preferences": "your Preferences",
        "allow_automatically": "Allow automatically",
        "standing_checks": "your Standing checks",
    }.get(str(payload.get("changes")), "")
    done = "Took out of" if payload.get("offer") == "still_want" else "Added to"
    return f"{done} {where}: {payload.get('change', '')}"


_OFFER = _Words(went=_offer_went)


def _words(kind: CardKind, payload: JsonObject) -> _Words:
    if keeps_with_atlas(kind, payload):
        return {"skill.save": _SKILL, "lessons.offer": _OFFER}.get(kind, _ROLODEX)
    match kind:
        case "email.send":
            return _EMAIL
        case "calendar.change":
            return _MEETING
        case "slack.send":
            return _SLACK
        case "imessage.send":
            return _TEXT
        case "crm.change":
            return _CRM
        case "notes.append":
            return _NOTE
        case "browser.send":
            return _WEBSITE
        case (
            "google.request"
            | "microsoft.request"
            | "credits.spend"
            | "instantly.send"
            | "app.launch"
            | "finance.write"
            | "finance.buy"
            | "tool.action"
            | "rule.change"
            | "auto_review.action"
            | "mac_app.use"
            | "screen_control.lease"
            | "skill.save"
            | "lessons.offer"
        ):
            return _SUMMARY
        case _:
            assert_never(kind)


def _text(kind: CardKind, payload: JsonObject, sent: Sent, summary: str, went: bool) -> str:
    words = _words(kind, payload)
    if went and words.went is not None:
        return words.went(payload, sent)
    if not went and words.not_went is not None:
        return words.not_went(payload)
    return words.done(summary) if went and words.done is not None else summary


def _who(to: list[str]) -> str:
    if not to:
        return "them"
    if len(to) == 1:
        return to[0]
    return f"{to[0]} and {len(to) - 1} more"


def _sent(kind: CardKind, payload: JsonObject, account: str, names: Mapping[str, str]) -> Sent:
    place = reach(kind, payload, account).place
    people = tuple(names.get(each, each) for each in recipients(kind, payload, account))
    subject, body = _words(kind, payload).said(payload)
    return Sent(people or ((place,) if place is not None else ()), subject, body)


def _text_of(payload: JsonObject, field: str) -> str:
    value = payload.get(field)
    return value if isinstance(value, str) else ""
