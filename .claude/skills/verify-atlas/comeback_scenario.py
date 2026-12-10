"""The productivity fixture's Comebacks (features/comebacks.md,
docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md): a chat whose turn opens
an Open item with a Next check, the scripted Comeback that check brings back to it, and the
fixture controls that make the check due and read where it went. Every reply is chosen by words
the user writes in the app, so a verifier drives each case from the chat:

- `Check back in <n> minutes`: the turn opens an Open item for the words before it (UpdateOpenItems,
  its Next check `<n>` minutes ahead) and ends on a question, so the item is the chat's.
- `When you come back, <what>` in any of the user's messages in the chat (the newest wins) picks
  what the Comeback does; `remind me once` when none says (`MODES` lists the words).
- `Take your time`: the turn runs, held at its first model call, until `fixture release-busy`.
- `Ask me which one`: the turn asks with a question widget and waits on the user's answer.
- `Note the shortlist on the issue`: a Linear comment that Auto Review holds on an approval card
  in the chat (needs `fixture connect`); the turn ends, and the card's decision wakes another.
- `Update item <id>: <text>`, `Stop following item <id>`, `Pause item <id>`: the real
  UpdateOpenItems write of that item from the chat.
- Any other message naming the Harbour or the Alfama gets one plain line back.

A run that comes due on an item no chat opened (a Wake-up, `This run follows up Open item`) asks
the user about it on a card, unless a scenario such as `ask-checks` scripted it first. Those
scenarios' replies would answer a Comeback too, since its first Task note reads the same line:
post them only after the Comebacks are driven.

What the real thing does that this doesn't: the live model's judgment (when to open an item, what
to say, when to stay silent: spec cases F1-F16)."""

import json
import re
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, Protocol

from card_tour import say  # beside this file, on the script's path

from atlas import config
from atlas.config_proactivity import WritingFirst
from atlas.store import comebacks, next_check_authority, open_items, open_items_file, wake_up_ends
from atlas.store.db import connect, transaction
from atlas.store.sessions import REPS_CHAT
from tests.api.open_item_writes import file_call
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_openai import FakeOpenAI, Hold, Part, ToolCall, conversation
from tests.fakes.side_calls import (
    is_side_call,
    is_status_line_call,
    is_title_call,
    status_line_reply,
)

type Json = dict[str, Any]
type Clock = Callable[[], datetime]

# The hidden wake of a Comeback (`harness.comeback_news.wake`), and the line every check's first
# Task note carries (`next_checks.context`).
WOKEN = "Nobody wrote. Open item"
CHECK = "This run follows up Open item"
_ITEM = re.compile(r"Nobody wrote\. Open item (\S+) from this chat")
_CAME_BACK = re.compile(r"You have written here on your own (\d+) times?")
CHECK_BACK = re.compile(r"[Cc]heck back in (\d+) minutes?")
_COME_BACK = re.compile(r"[Ww]hen you come back, ([^.!?\n]+)")
_AGAIN = re.compile(r"check again in (\d+) minutes?")
BUSY_WORDS = "Take your time"
WAIT_WORDS = "Note the shortlist on the issue"
ASK_WORDS = "Ask me which one"
# The user's own words about an item by its id: a change to its text, or to whether Atlas
# follows it (the app has no other way for an item with no card).
_UPDATE = re.compile(r"Update item (\w+): ([^\n]+)")
_TRACKING = re.compile(r"(Stop following|Pause) item (\w+)")

NEWS = (
    "The Harbour dropped to €180 a night since we spoke, so it's now my pick over the Alfama. "
    "Nothing gets booked until you say yes, and you can tell me to drop it."
)
REMIND = (
    "Still holding both for you: the Harbour or the Alfama? Nothing gets booked until you say "
    "yes, and you can tell me to drop it."
)
PRIVATE = "Nothing new on the hotels; staying quiet."
# What a slow Comeback says once it has looked (`take your time and check again`).
LOOKED = "Looked at both rates again; nothing settled yet. I'll look once more shortly."
ASKED = "I've narrowed it to two: the Harbour or the Alfama. Which should I go with?"
QUESTION: Json = {
    "prompt": "Which hotel should I hold?",
    "options": [
        {"label": "Harbour", "value": "Hold the Harbour", "style": "primary"},
        {"label": "Alfama", "value": "Hold the Alfama"},
    ],
    "allowCustom": True,
}
HOTEL = "reservations@harbour-hotel.example"
# An approval turn's message after its card, which the engine refuses while the card holds the
# turn, and the words it then ends on, which stay its own: so its task waits on the card.
NOTED = "The note on ENG-42 waits for your yes."
HELD = "The note on ENG-42 waits for the user's yes."

# What a Comeback does, by the words after `When you come back, `: the first whose words the
# user's are found in, so the longer go first.
MODES = (
    (
        "take your time and check again",
        "sets its Next check `<n>` minutes on, runs held until `release-busy`, then says it looked;"
        " the Comeback that check brings tells the news",
    ),
    ("tell me the news and check again", "speaks, and sets its Next check `<n>` minutes on"),
    ("check again", "sets its Next check `<n>` minutes on, silently (`... quietly`)"),
    (
        "clear the check and tell me the news",
        "clears its Next check (waiting for the hotels to write), then speaks",
    ),
    ("tell me the news", "speaks (SendToUser); the Next check is cleared, waiting for news"),
    ("stay silent", "ends on nothing"),
    ("keep it to yourself", "ends on words alone, which stay private"),
    ("close it", "closes the item, silently"),
    ("draft the email", "a draft email to the Harbour, a card in the chat"),
    ("comment on the issue", "a Linear comment Auto Review holds: an approval card in the chat"),
    ("ask me", "a line of news and a question widget"),
    ("take your time", "runs, held at its first model call until `release-busy`, then speaks"),
    ("remind me once", "speaks when the note says it came back 0 times, else ends on nothing"),
)
# The reason a Comeback that cleared its Next check gives: words only its later calls carry.
CLEARED = "waiting for the hotels to write"
REMIND_ONCE = "remind me once"
SLOW_AGAIN = "take your time and check again"


class Fixture(Protocol):
    """What these scenarios use of the engine fixture: its clock, which `fixture clock` moves, and
    its scripted model."""

    model: FakeOpenAI

    def clock(self) -> datetime: ...


class _Busy(Hold):
    """`Take your time`'s hold: released by `fixture release-busy`, then armed again, so a later
    turn holds there too."""

    def release(self) -> None:
        super().release()
        with self._lock:
            self._released = False
            self._waiters = []
            self._reached.clear()


BUSY = _Busy()


def script(model: FakeOpenAI, clock: Clock, *, address: str, issue: str) -> None:
    """Every reply of the Comeback chats, each a fallback routed by the user's words and the
    step the turn is at, so they hold for any number of chats and turns."""
    for words, title in (("hotel in Lisbon", "Lisbon hotel"), ("flight to Porto", "Porto flight")):
        model.fallback_reply(json.dumps({"title": title}), when=_titling(words))
    _opening(model, clock)
    _other_turns(model, issue)
    for mode, _ in MODES:
        if mode in (REMIND_ONCE, SLOW_AGAIN):
            continue
        for step, parts in enumerate(_steps(mode, clock, address=address, issue=issue)):
            model.fallback_reply(*parts, when=_comeback(mode, step))
    model.fallback_reply(say(REMIND, end_turn=True), when=_comeback(REMIND_ONCE, 0, first=True))
    # The first Comeback sets a later check, then works on past it; the next one tells the news.
    model.fallback_reply(_later(clock), when=_comeback(SLOW_AGAIN, 0, first=True))
    model.fallback_reply(
        BUSY, say(LOOKED, end_turn=True), when=_comeback(SLOW_AGAIN, 1, first=True)
    )
    model.fallback_reply(say(NEWS, end_turn=True), when=_comeback(SLOW_AGAIN, 0, first=False))
    model.fallback_reply("", when=_comeback(REMIND_ONCE, 0, first=False))
    model.fallback_reply(ToolCall("AskUserQuestion", _check_question), when=_wake_up(asked=False))
    model.fallback_reply("Noted; I'll keep following it.", when=_wake_up(asked=True))


def _opening(model: FakeOpenAI, clock: Clock) -> None:
    def added(body: Json) -> Json:
        said = _said(body)
        found = CHECK_BACK.search(said)
        minutes = int(found.group(1)) if found else 60
        # The user's own words only: a page's ask box and a card's discussion put the page or
        # the card before them, ending with the line their words start on.
        ask = said[: found.start()].rsplit("\n", 1)[-1].strip(" .,;") if found else ""
        return {
            "action": "add",
            "text": ask or "The user's ask in this chat.",
            "done_when": "The user has chosen, or dropped it.",
            "next": "Ask which one to go with.",
            "waiting_on": "user",
            "check_at": clock().timestamp() + minutes * 60,
            "check_reason": "to look again while the user decides",
            "evidence": "The user asked for this in the chat.",
        }

    opening = _turn(lambda said: bool(CHECK_BACK.search(said)))
    model.fallback_reply(ToolCall("UpdateOpenItems", file_call(added)), when=opening(0))
    model.fallback_reply(say(ASKED, end_turn=True), when=_talks(opening(1)))
    model.fallback_reply(ASKED, when=_silent(opening(1)))


def _other_turns(model: FakeOpenAI, issue: str) -> None:
    model.fallback_reply(
        status_line_reply("is comparing the two hotels"),
        when=lambda body: (
            is_status_line_call(body)
            and BUSY_WORDS in json.dumps(body.get("input"), ensure_ascii=False)
        ),
    )
    busy = _turn(lambda said: BUSY_WORDS in said)
    model.fallback_reply(
        ToolCall(
            "TodoWrite",
            {
                "todos": [{"id": "hotels", "content": "Compare hotels", "status": "in_progress"}],
                "merge": False,
            },
        ),
        BUSY,
        when=busy(0),
    )
    model.fallback_reply(
        say(
            "Compared them: the Harbour is quieter, the Alfama nearer the old town.", end_turn=True
        ),
        when=busy(1),
    )
    waits = _turn(lambda said: WAIT_WORDS in said)
    model.fallback_reply(_comment(issue), when=waits(0))
    model.fallback_reply(say(NOTED, end_turn=True), when=waits(1))
    model.fallback_reply(HELD, when=waits(2))
    asks = _turn(lambda said: ASK_WORDS in said)
    model.fallback_reply(
        ToolCall("SendToUser", {"type": "widget", "widget": QUESTION}), when=asks(0)
    )
    _item_turns(model)
    picked = _turn(
        lambda said: (
            not CHECK_BACK.search(said)
            and not _UPDATE.search(said)
            and not _TRACKING.search(said)
            and BUSY_WORDS not in said
            and WAIT_WORDS not in said
            and ASK_WORDS not in said
            and ("Harbour" in said or "Alfama" in said or bool(_COME_BACK.search(said)))
        )
    )
    model.fallback_reply(
        say("Noted. Nothing gets booked until you say go.", end_turn=True), when=picked(0)
    )
    # A card decided in one of these chats after its turn ended wakes a turn of its own there.
    model.fallback_reply(say("Okay, that's settled.", end_turn=True), when=_decided)
    # The user's pick on the `ask me` question, however the engine words it.
    model.fallback_reply(
        say("Holding that one for you; nothing is booked until you say go.", end_turn=True),
        when=_picked_an_option,
    )


def _picked_an_option(body: Json) -> bool:
    """The first call of the turn the user's answer to `QUESTION` started."""
    if not _run(body):
        return False
    words, after = _last_user(body)
    values = [str(option["value"]) for option in QUESTION["options"]]
    return any(value in words for value in values) and _calls(after) == 0


def _decided(body: Json) -> bool:
    """The first call of a turn a card's decision woke in a chat these replies opened."""
    if not _run(body):
        return False
    words, after = _last_user(body)
    opened = any(
        item.get("role") == "user" and CHECK_BACK.search(str(item.get("content", "")))
        for item in conversation(body)
    )
    return opened and words.startswith("[The user pressed") and _calls(after) == 0


def _item_turns(model: FakeOpenAI) -> None:
    """`Update item <id>: <text>` writes that item's text; `Stop following item <id>` and `Pause
    item <id>` stop or pause following it: each the real UpdateOpenItems write, from the chat."""

    def updated(body: Json) -> Json:
        found = _UPDATE.search(_said(body))
        assert found is not None
        return {
            "action": "edit",
            "id": found.group(1),
            "text": found.group(2).strip(" ."),
            "evidence": "The user changed it in the chat.",
        }

    def tracked(body: Json) -> Json:
        found = _TRACKING.search(_said(body))
        assert found is not None
        how = "stopped" if found.group(1) == "Stop following" else "paused"
        return {
            "action": "edit",
            "id": found.group(2),
            "monitoring": how,
            "inactive_reason": "The user asked in the chat.",
            "check_at": None,
            "evidence": "The user asked in the chat.",
        }

    for pattern, arguments, said in (
        (_UPDATE, updated, "Updated that item."),
        (_TRACKING, tracked, "Done: I've stopped looking at it for now."),
    ):
        turn = _turn(lambda words, pattern=pattern: bool(pattern.search(words)))
        model.fallback_reply(ToolCall("UpdateOpenItems", file_call(arguments)), when=turn(0))
        model.fallback_reply(say(said, end_turn=True), when=turn(1))


def _steps(mode: str, clock: Clock, *, address: str, issue: str) -> list[tuple[Part, ...]]:
    """The replies of a Comeback in `mode`, one per model call."""
    news = say(NEWS, end_turn=True)
    match mode:
        case "tell me the news and check again":
            return [(_later(clock),), (news,)]
        case "check again":
            return [(_later(clock),), ("",)]
        case "tell me the news":
            return [(news,)]
        case "clear the check and tell me the news":
            return [(ToolCall("UpdateOpenItems", file_call(_cleared)),), (news,)]
        case "stay silent":
            return [("",)]
        case "keep it to yourself":
            return [(PRIVATE,)]
        case "close it":
            return [(ToolCall("UpdateOpenItems", file_call(_closed)),), ("",)]
        case "draft the email":
            draft = {
                "platform": "email",
                "account": address,
                "to": [HOTEL],
                "subject": "A room for 12-15 May",
                "body": "Hello,\n\nCould you hold a double room for 12-15 May at €180 a night?",
            }
            return [
                (ToolCall("DraftExternalMessage", draft),),
                (say("The email to the Harbour waits for your Send.", end_turn=True),),
            ]
        case "comment on the issue":
            return [
                (_comment(issue),),
                (say(NOTED, end_turn=True),),
                (HELD,),
            ]
        case "take your time":
            return [
                (
                    ToolCall(
                        "TodoWrite",
                        {
                            "todos": [
                                {"id": "check", "content": "Check update", "status": "in_progress"}
                            ],
                            "merge": False,
                        },
                    ),
                    BUSY,
                ),
                (news,),
            ]
        case "ask me":
            return [
                (
                    say("The Harbour dropped to €180 a night."),
                    ToolCall("SendToUser", {"type": "widget", "widget": QUESTION}),
                )
            ]
    raise ValueError(f"no Comeback mode {mode!r}")


def _later(clock: Clock) -> ToolCall:
    def advanced(body: Json) -> Json:
        found = _AGAIN.search(_mode(body))
        minutes = int(found.group(1)) if found else 60
        return {
            "action": "advance",
            "id": _item(body),
            "check_at": clock().timestamp() + minutes * 60,
            "check_reason": "to look at the rates again",
            "evidence": "Looked at both hotels' rates again.",
        }

    return ToolCall("UpdateOpenItems", file_call(advanced))


def _cleared(body: Json) -> Json:
    return {
        "action": "edit",
        "id": _item(body),
        "check_at": None,
        "check_reason": CLEARED,
        "evidence": "Both hotels said they will write when the rates change.",
    }


def _closed(body: Json) -> Json:
    return {
        "action": "resolve",
        "id": _item(body),
        "resolution": "dropped",
        "evidence": "The user asked to drop it.",
    }


def _comment(issue: str) -> ToolCall:
    return ToolCall(
        "CreateLinearComment",
        lambda body: {
            "request_id": f"comeback-note-{len(conversation(body))}-{int(time.time())}",
            "fields": {"issueId": issue, "body": "Hotel shortlist: the Harbour, the Alfama."},
        },
    )


def _check_question(body: Json) -> Json:
    found = re.search(CHECK + r" (\w+)\.", json.dumps(body.get("input")))
    return {
        "open_item": found.group(1) if found else "",
        "questions": [
            {"question": "Should Atlas follow this up now?", "options": ["Yes", "Not yet"]}
        ],
    }


# Where a request is.


def _run(body: Json) -> bool:
    return not is_side_call(body) and not in_computer_use(body)


def _last_user(body: Json) -> tuple[str, list[Json]]:
    """The newest user message's words (a hidden wake's included) and what followed it."""
    said = conversation(body)
    at = max(
        (i for i, item in enumerate(said) if item.get("role") == "user"),
        default=-1,
    )
    return (str(said[at].get("content", "")) if at >= 0 else "", said[at + 1 :])


def _calls(after: list[Json]) -> int:
    return sum(item.get("type") == "function_call" for item in after)


def _said(body: Json) -> str:
    return _last_user(body)[0]


def _turn(said: Callable[[str], bool]) -> Callable[[int], Callable[[Json], bool]]:
    """A user's turn whose message `said` accepts, at its `step`th model call: their own words,
    never a hidden wake or a card's decision (each starts with a bracketed note)."""

    def at(step: int) -> Callable[[Json], bool]:
        def matched(body: Json) -> bool:
            if not _run(body):
                return False
            words, after = _last_user(body)
            return not words.startswith("[") and said(words) and _calls(after) == step

        return matched

    return at


def _talks(when: Callable[[Json], bool]) -> Callable[[Json], bool]:
    return lambda body: when(body) and "SendToUser" in _tools(body)


def _silent(when: Callable[[Json], bool]) -> Callable[[Json], bool]:
    return lambda body: when(body) and "SendToUser" not in _tools(body)


def _tools(body: Json) -> set[str]:
    return {str(tool.get("name")) for tool in body.get("tools", [])}


def _mode(body: Json) -> str:
    """The newest `When you come back, …` the user wrote in the chat, lower-cased; REMIND_ONCE
    when none."""
    found = [
        match.group(1).strip().lower()
        for item in conversation(body)
        if item.get("role") == "user"
        for match in _COME_BACK.finditer(str(item.get("content", "")))
    ]
    return found[-1] if found else REMIND_ONCE


def _mode_of(body: Json) -> str:
    wrote = _mode(body)
    return next((mode for mode, _ in MODES if mode in wrote), REMIND_ONCE)


def _comeback(mode: str, step: int, *, first: bool | None = None) -> Callable[[Json], bool]:
    """A Comeback's `step`th model call when the chat's words pick `mode`; with `first`, only
    when its note says it wrote there on its own 0 times since the user wrote (True) or more
    (False)."""

    def matched(body: Json) -> bool:
        if not _run(body):
            return False
        words, after = _last_user(body)
        if WOKEN not in words or _calls(after) != step or _mode_of(body) != mode:
            return False
        return first is None or (_came_back(body) == 0) == first

    return matched


def _came_back(body: Json) -> int:
    """How many times the newest Task note says Atlas wrote there on its own since the user
    wrote."""
    found = _CAME_BACK.findall(json.dumps(body.get("input"), ensure_ascii=False))
    return int(found[-1]) if found else 0


def _item(body: Json) -> str:
    found = _ITEM.search(_said(body))
    if found is None:
        raise ValueError("not a Comeback")
    return found.group(1)


def _wake_up(*, asked: bool) -> Callable[[Json], bool]:
    """An Open item check's Wake-up (never a Comeback): before its question (`asked` False) or
    after."""

    def matched(body: Json) -> bool:
        if not _run(body) or CHECK not in json.dumps(body.get("input"), ensure_ascii=False):
            return False
        said = conversation(body)
        if any(WOKEN in str(item.get("content", "")) for item in said):
            return False
        return any(item.get("type") == "function_call_output" for item in said) == asked

    return matched


def _titling(words: str) -> Callable[[Json], bool]:
    return lambda body: is_title_call(body) and words in json.dumps(body, ensure_ascii=False)


# The fixture's controls (`fixture <name> [<json>]`).


def _due(fixture: Fixture, given: Json) -> Json:
    """`{"item": "<id>"}`'s Next check a minute past on the engine's clock, even one waiting for
    news with none (as if a later check had been set), or else every open chat item's that has
    one: the next pass finds it due."""
    now = fixture.clock().timestamp()
    named = str(given.get("item") or "")
    with closing(connect()) as database, transaction(database):
        made = []
        for identifier in [named] if named else _chat_items(database):
            item = open_items.get(database, identifier)
            if item is None or item.status != "open" or (item.check_at is None and not named):
                continue
            database.execute("UPDATE open_items SET check_at=? WHERE id=?", (now - 60, item.id))
            made.append(item.id)
        open_items_file.write(database)
    if not made:
        raise ValueError('No open item to make due: name one with {"item": "<id>"}.')
    return {"due": made}


def _listed(fixture: Fixture, _given: Json) -> Json:
    """The chats' items with their Next checks and where each would go now, every `atlas.check`
    row with its end, the notices, the check cards and how many chats there are."""
    now = fixture.clock().timestamp()
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT o.id,json_extract(o.context_json,'$.item'),o.version,o.stage,o.task_id,"
            "t.status,t.trigger,t.session_id FROM proactive_observations o "
            "LEFT JOIN tasks t ON t.id=o.task_id WHERE o.source='atlas.check' "
            "ORDER BY o.received_at"
        ).fetchall()
        ends = wake_up_ends.of(database, [row[0] for row in rows], now=now)
        return {
            "now": _at(now),
            "chats": database.execute(
                f"SELECT COUNT(*) FROM sessions WHERE {REPS_CHAT}"
            ).fetchone()[0],
            "items": [
                _item_line(database, identifier, now) for identifier in _open_items(database)
            ],
            "check_rows": [
                {
                    "item": item,
                    "version": version,
                    "stage": stage,
                    "task": task,
                    "task_status": status,
                    "kind": "comeback" if trigger == "chat" else trigger,
                    "session": session,
                    "end": ends[row_id].said if row_id in ends else None,
                }
                for row_id, item, version, stage, task, status, trigger, session in rows
            ],
            "notices": [
                dict(
                    zip(
                        ("kind", "heading", "session", "writes_first", "delivered", "device"),
                        n,
                        strict=True,
                    )
                )
                for n in database.execute(
                    "SELECT kind,heading,session_id,writes_first,delivered,device_id "
                    "FROM task_notifications ORDER BY created_at"
                )
            ],
            "check_cards": [
                dict(zip(("task", "title", "item", "visible", "task_status"), card, strict=True))
                for card in database.execute(
                    "SELECT c.task_id,c.title,c.open_item_id,c.visible,t.status "
                    "FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
                    "WHERE c.origin_kind='check' ORDER BY c.scheduled_at"
                )
            ],
        }


def _item_line(database: Any, identifier: str, now: float) -> Json:
    item = open_items.get(database, identifier)
    assert item is not None
    kept = next_check_authority.of(database, identifier)
    goes = comebacks.destination(database, item)
    return {
        "id": item.id,
        "text": item.text,
        "monitoring": item.monitoring,
        "next_check": _at(item.check_at) if item.check_at is not None else None,
        "due_in_seconds": round(item.check_at - now) if item.check_at is not None else None,
        "check_reason": item.check_reason,
        "origin": kept.origin if kept else None,
        "goes": _where(goes),
    }


def _where(goes: comebacks.Destination) -> str:
    match goes:
        case comebacks.Comeback(session_id=session_id):
            return f"Comeback in chat {session_id}"
        case comebacks.Hold(why=why):
            return f"Hold: {why}"
        case _:
            return "Wake-up"


def _open_items(database: Any) -> list[str]:
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM open_items WHERE status='open' ORDER BY created_at"
        )
    ]


def _chat_items(database: Any) -> list[str]:
    return [
        identifier
        for identifier in _open_items(database)
        if (item := open_items.get(database, identifier)) is not None
        and not isinstance(comebacks.destination(database, item), comebacks.WakeUp)
    ]


def _at(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat(timespec="seconds")


def _wake_up_writes(fixture: Fixture, given: Json) -> Json:
    """The next Open item check's Wake-up (never a Comeback) writes an item, then ends quietly:
    `{"item": "<id>"}` adds to that one (a chat's, say), `{"text": "<words>"}` opens a new one,
    its Next check 30 minutes on, so Atlas's own work is its first writer."""
    if given.get("item"):
        write: Json = {
            "action": "advance",
            "id": str(given["item"]),
            "evidence": "A Wake-up found more.",
        }
    else:
        write = {
            "action": "add",
            "text": str(given["text"]),
            "done_when": "It is settled.",
            "next": "Look for news on it.",
            "waiting_on": "them",
            "check_at": fixture.clock().timestamp() + 1800,
            "evidence": "A Wake-up found it.",
        }
    fixture.model.reply(ToolCall("UpdateOpenItems", file_call(write)), when=_wake_up(asked=False))
    return {"queued": f"the next check's Wake-up writes {given.get('item') or given['text']!r}"}


def _release_busy(_fixture: Fixture, _given: Json) -> Json:
    reached = BUSY.reached()
    BUSY.release()
    return {"released": "the busy turn", "it_had_reached_the_hold": reached}


def _proactivity(_fixture: Fixture, given: Json) -> Json:
    """config.yaml's `proactivity: enabled`, read on every pass."""
    current = config.setting("proactivity")
    section = dict(current) if isinstance(current, dict) else {}
    section["enabled"] = bool(given["enabled"])
    config.save_value("proactivity", section)
    return {"proactivity": section}


def _writing_first(_fixture: Fixture, given: Json) -> Json:
    """The user's hours for Atlas writing first (`{"hours": {"start": "09:00", "end": "10:00"}}`,
    or `{"hours": null}` for any hour) and the most notifications a day (`{"notifications_a_day":
    0}` is the user's "stop pinging me"), each kept when not given, with their time zone (`"zone"`,
    UTC when not given), since the hours hold only once the zone is known."""
    config.save_rep_timezone(str(given.get("zone") or "UTC"))
    saved = config.writing_first().saved()
    saved |= {key: given[key] for key in ("hours", "notifications_a_day") if key in given}
    config.save_writing_first(WritingFirst.model_validate(saved))
    return {"writing_first": config.writing_first().saved(), "zone": str(config.rep_timezone())}


SCENARIOS: dict[str, Callable[[Fixture, Json], Json]] = {
    "comeback-due": _due,
    "comebacks": _listed,
    "release-busy": _release_busy,
    "wake-up-writes": _wake_up_writes,
    "proactivity": _proactivity,
    "writing-first": _writing_first,
}
