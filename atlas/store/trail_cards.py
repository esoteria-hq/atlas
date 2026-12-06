"""The Trail's decided cards: each card that went out, failed or may have gone, worded for What
Atlas did from its executed payload: what it was, who it reached, on whose say-so and its worth
when it went. The say-so is what truly let it go (.scratch/approvals-auto-review/issues/07): the
user's click or spoken approve on its card (an Auto Review card's Allow once is the card it held,
listed once), one of their routines, or, for a card Atlas carried out with nobody deciding it
(`requested_actions`), one of their Auto Review rules, the account's Always allow, Auto Review, or
their request or Atlas's own work with nothing checking it; such a card that went is a Result in
Home's Today's output (`went_without_card`). A card with no deal behind it carries no figure; one
that went so is an answer, one of the month's answers (`month_worth.ANSWERED`). A card that changed
only what the user keeps with Atlas (`card_recipients.keeps_with_atlas`: a Rolodex delete, a skill
saved) reached no one and is worth nothing of its own: once it went it is done for the user
(`done`, its receipt naming the other pages it changed), with no figure and no answer; a skill
is worded without the word ("Learned how to do “Renewal account summary”"), and one the skill
review saved itself went on Atlas's own say-so and carries its Undo (`undo`). A send
that went and that Atlas's own work later made again, unsent (`sends_not_made_again`), says it
wasn't sent again. A dismissed card did nothing, so it isn't on the Trail. No network and no
model."""

import json
import sqlite3
from collections.abc import Callable, Mapping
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
    Sent,
    Undo,
    atlas_tasks,
    place_of_session,
    places,
    routine_tasks,
)

# A decided card's record is this and the card's id.
CARD = "card:"
# An Auto Review card's kind (`tools.auto_review_gate.KIND`).
AUTO_REVIEW = month_worth.AUTO_REVIEW


def decided_cards(database: sqlite3.Connection) -> list[Entry]:
    """Each card that was sent, failed or may have gone, as of when it was decided."""
    rows = database.execute(
        "SELECT a.id, a.session_id, a.kind, a.payload, a.summary, a.status, a.problem,"
        " COALESCE(a.decided_at, a.created_at), s.source,"
        " COALESCE((SELECT task_id FROM action_reviews WHERE card_id = a.id),"
        "  (SELECT task_id FROM requested_actions WHERE action_id = a.id)), a.account,"
        " EXISTS(SELECT 1 FROM requested_actions WHERE action_id=a.id),"
        f" r.allowed_by, r.allowed_rule, a.decided_by, {month_worth.ANSWERED},"
        f" {sends_not_made_again.TIMES}, a.outcome, a.area"
        " FROM approvals a JOIN sessions s ON s.id = a.session_id"
        " LEFT JOIN requested_actions r ON r.action_id = a.id"
        f" WHERE {month_worth.DECIDED}",
        month_worth.DECIDED_PARAMS,
    ).fetchall()
    if not rows:
        return []
    routines = routine_tasks(database)
    own = atlas_tasks(database)
    by_session = {
        str(session): routines[str(task)]
        for task, session in database.execute("SELECT id, session_id FROM tasks")
        if str(task) in routines
    }
    worths = card_worth.worth_of_cards(database, [str(row[0]) for row in rows])
    pages = places(database)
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
        routine = routines.get(str(task_id)) if task_id else None
        routine = routine or by_session.get(session_id)
        went = status == "sent"
        reached = _sent(kind, payload, str(account), names)
        worth = worths.get(card_id) if went and not kept else None
        # What went out stays on the user's own things: their notes, what they keep with Atlas,
        # or their own calendar with no guests.
        stays = facts(kind).stays_with_the_user or kept
        out = went and not stays and not _words(kind, payload).alone(reached)
        undo = _undo(kind, payload, went, outcome)
        text = _text(kind, payload, reached, summary, went)
        entries.append(
            Entry(
                id=CARD + str(card_id),
                kind="did",
                at=at,
                # An undone one says so first, which a row cut short beside a receipt still shows,
                # and its About says what is true now, not why it was done.
                text=f"Undone: {text[:1].lower()}{text[1:]}" if undo == "undone" else text,
                detail=undone_said(payload)
                if undo == "undone"
                else (_words(kind, payload).about(payload) or _not_sent_again(again))
                if went
                else _why(status, problem),
                origin=facts(kind).trail_origin,
                link=place_of_session(pages, source, session_id).link,
                out=out,
                # A skill the review saved itself waited on nobody: Atlas did it on its own.
                by=By("own")
                if _saved_by_atlas(kind, payload)
                else _by(
                    routine,
                    None if decided else Allowed(allowed_by or "asked", rule),
                    decided_by,
                    account=str(account),
                    own=str(task_id) in own,
                ),
                worth=worth,
                # Went with no money to point to: its tag reads Answer, one of the month's answers
                # (`month_worth.ANSWERED`, read with the card so the two never differ).
                answer=bool(answered),
                worth_shown=not kept,
                done=went and kept,
                changed=_words(kind, payload).changed(payload) if went else (),
                # A tool's write has no words of its own to show: its receipt shows none.
                sent=reached if reached.to or reached.subject or reached.body else None,
                went_without_card=out and not decided,
                yes=_words(kind, payload).yes(payload),
                task_id=str(task_id) if task_id else None,
                undo=undo,
                session_id=session_id,
                area=area,
            )
        )
    return entries


def _saved_by_atlas(kind: CardKind, payload: JsonObject) -> bool:
    return kind == "skill.save" and payload.get(SAVED_BY_ATLAS) is True


def _undo(kind: CardKind, payload: JsonObject, went: bool, outcome: str | None) -> Undo | None:
    """A skill the review saved itself can be undone once (`skill_suggestions.undo`); nothing
    else on the Trail has an Undo."""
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
    """Whose say-so a card went on. `allowed` is what let one nobody decided go: a rule, Always
    allow (on `account`) or Auto Review says so; with nothing checking it, Atlas's own work's edits
    went on Atlas's say-so alone, a routine's on the routine's, the rest on the user's request.
    A card the user decided went on their spoken approve, typed "send it" or click, a routine's
    draft too: the routine only drafted it."""
    if allowed is not None:
        if allowed.by == "rule":
            return By("rule", allowed.rule)
        if allowed.by == "always_allow":
            return By("always_allow", account)
        if allowed.by == "auto_review":
            # What the user asked for went because they asked; Auto Review is named only for
            # Atlas's own work and a routine's.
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
    """A send that went, which Atlas's own work later made again and didn't send
    (`sends_not_made_again`): said on its row, so the skipped repeat leaves a trace."""
    if not times:
        return None
    if times == 1:
        return "Atlas didn't send it again later."
    return f"Atlas didn't send it again later ({times} times)."


# What a card that failed says first on What Atlas did, before why.
DIDNT_GO = "Didn't go"


def _why(status: str, problem: str | None) -> str:
    if status == "failed":
        return f"{DIDNT_GO}: {problem}" if problem else DIDNT_GO
    return problem or "Atlas can't tell whether it went"


# What a meeting card's yes did, as its yes word says it (`api/yes_words`): an invite's answer
# by which answer it was, and a cancel of a meeting someone else organized as declining it.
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
    """A meeting card's yes; None for one kept in a shape that names no change it knows."""
    try:
        return calendar_yes_word_of(payload)
    except KeyError:
        return None


@dataclass(frozen=True, kw_only=True)
class _Words:
    """How the Trail words one kind of card: its line once it went (`went`, from its payload and
    what it sent; else `done`, from its summary; neither says its summary), and when it didn't
    (`not_went`, else its summary); its About line once it went (`about`); what it said besides
    who it reached (`said`: its subject and words); whether, with whom it reached, it stayed with
    the user (`alone`: their own calendar with no guests); and the yes its card said where the
    store knows it (`yes`: an invite's, `calendar_yes_word`), which Home's Result says gone
    through ("Accepted"); and what else it changed of what the user keeps (`changed`: the pages a
    Rolodex delete rewrote without what it deleted)."""

    went: Callable[[JsonObject, Sent], str] | None = None
    done: Callable[[str], str] | None = None
    not_went: Callable[[JsonObject], str] | None = None
    about: Callable[[JsonObject], str | None] = lambda _payload: None
    said: Callable[[JsonObject], tuple[str | None, str]] = lambda _payload: (None, "")
    alone: Callable[[Sent], bool] = lambda _sent: False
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
    alone=lambda sent: not sent.to,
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
# Its summary says it: a tool's write has no words of its own to show.
_SUMMARY = _Words()
# A Rolodex delete or forget's summary names it by its first word ("Delete from your Rolodex:
# Sam Cole", `rolodex_deletes.named`), which once it went says it done.
_DONE = {"Delete": "Deleted", "Forget": "Forgot"}


def _rolodex_done(summary: str) -> str:
    verb, _, rest = summary.partition(" ")
    return f"{_DONE[verb]} {rest}" if verb in _DONE else summary


def _rolodex_changed(payload: JsonObject) -> tuple[str, ...]:
    """The pages a Rolodex write rewrote beside what it deleted (its ties: a deal's people, a
    group's members, a company, a [[link]]), each by the name its new text gives it."""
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
# A skill saved, worded without the word: the app never shows skills
# (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md).
_LEARNED = {"save": ("Learned", "Couldn't learn"), "update": ("Improved", "Couldn't improve")}


def _learned(payload: JsonObject, went: bool) -> str:
    did, didnt = _LEARNED["update" if payload.get("action") == "update" else "save"]
    return f"{did if went else didnt} how to do “{called(payload)}”"


_SKILL = _Words(
    went=lambda payload, _sent: _learned(payload, True),
    not_went=lambda payload: _learned(payload, False),
    # Why the review saved it, said to the user, unless it speaks of skills.
    about=lambda payload: said_plainly(_text_of(payload, "why")),
)


def _offer_went(payload: JsonObject, _sent: Sent) -> str:
    """What a Lessons offer's yes changed: "Added to your Preferences: Stop bringing me …", "Set
    what Atlas brings you to Eager"."""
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
    """Each kind's words, a card that changes only what the user keeps with Atlas by what it
    keeps; a kind with no case fails type checking at `assert_never`."""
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
            | "sales.quote"
            | "rule.change"
            | "auto_review.action"
            | "mac_app.use"
            | "skill.save"
            | "lessons.offer"
        ):
            return _SUMMARY
        case _:
            assert_never(kind)


def _text(kind: CardKind, payload: JsonObject, sent: Sent, summary: str, went: bool) -> str:
    """What it was, in the past tense when it went: "Emailed Priya Shah: Contract"."""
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
    """Who it reached (`card_recipients`: its people by the name on their Rolodex page, from
    `names`, else the one place it names), its subject and its words."""
    place = reach(kind, payload, account).place
    people = tuple(names.get(each, each) for each in recipients(kind, payload, account))
    subject, body = _words(kind, payload).said(payload)
    return Sent(people or ((place,) if place is not None else ()), subject, body)


def _text_of(payload: JsonObject, field: str) -> str:
    value = payload.get(field)
    return value if isinstance(value, str) else ""
