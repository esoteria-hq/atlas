"""A chat that sent a progress update, kept working and wrote its result as plain words is told
once, as Grok Bot tells it, that nobody saw them, and sends the result; words it still ends on are
sent for it, so a result is never lost
(docs/adr/2026-11-07-an-undelivered-result-is-reminded-once-as-grok-bot-does.md). A click on a
chat card that wakes Atlas, which then writes its reply as plain words, is told the same way.
Words written straight after a message are told too, and so are words a turn ends on while its
helpers work; after those reminders only a send reaches the user, so a correction does and a
waiting line or a closing note doesn't
(docs/adr/2026-11-11-a-chat-tells-every-update-and-never-narrates-a-wait.md). A run a helper's
report woke is told too, whether or not it sent anything, and after that only its send reaches the
user (docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md)."""

import json
import time
from contextlib import closing
from typing import Any

import pytest

from atlas.harness.speaking import UNSENT_ANSWER
from atlas.harness.undelivered_reply import UNDELIVERED_REPLY, UNSENT_WAKE_REPLY
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.holds import Hold
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def send(content: str, **more: Any) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


def _told(body: Json) -> bool:
    return UNDELIVERED_REPLY in json.dumps(body["input"], ensure_ascii=False)


def _shown(rpc: Rpc, session_id: str) -> list[str]:
    reply = rpc.call("session.history", {"session_id": session_id})["messages"][-1]
    return [part["content"] for part in reply["parts"] if part["kind"] == "message"]


def _unsent_answers() -> int:
    with closing(connect()) as database:
        return database.execute(
            "SELECT COUNT(*) FROM run_marks WHERE name=?", (UNSENT_ANSWER,)
        ).fetchone()[0]


SCORES = "Globex: toss-up leaning yes. Acme: likely. Contoso and Fabrikam: no dates yet."
OPEN_ITEMS = ToolCall(
    "UpdateOpenItems",
    {"action": "write", "expected_revision": 0, "block": "## Contoso next step\nOwner: user"},
)


def test_a_result_written_as_words_after_a_progress_update_is_sent_once_reminded(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # E011: the teaser went beside an Open items write, the scores as plain words after it.
    fake_openai.reply(send("Two of the four deals have real movement."), OPEN_ITEMS, when=_chat)
    fake_openai.reply(SCORES, when=_chat)
    fake_openai.reply(send(SCORES, end_turn=True), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Score my deals.")

    calls = [body for body in fake_openai.requests if _chat(body)]
    assert [_told(body) for body in calls] == [False, False, True]
    assert _sent(events) == ["Two of the four deals have real movement.", SCORES]
    assert _shown(rpc, session) == ["Two of the four deals have real movement.", SCORES]
    assert _unsent_answers() == 0


def test_words_it_still_ends_on_after_the_reminder_are_sent_for_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Two of the four deals have real movement."), OPEN_ITEMS, when=_chat)
    fake_openai.reply(SCORES, when=_chat)
    fake_openai.reply(f"Here they are. {SCORES}", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Score my deals.")

    assert _sent(events) == [
        "Two of the four deals have real movement.",
        f"Here they are. {SCORES}",
    ]
    assert _shown(rpc, session)[-1] == f"Here they are. {SCORES}"
    assert _unsent_answers() == 1


def test_the_reminder_goes_once_a_run(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(send("Checking."), OPEN_ITEMS, when=_chat)
    fake_openai.reply("A note to myself.", when=_chat)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}), when=_chat)
    fake_openai.reply(send("Still checking."), OPEN_ITEMS, when=_chat)
    fake_openai.reply(SCORES, when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Score my deals.")

    calls = [body for body in fake_openai.requests if _chat(body)]
    assert len(calls) == 5
    assert json.dumps(calls[-1]["input"], ensure_ascii=False).count(UNDELIVERED_REPLY) == 1
    assert _sent(events) == ["Checking.", "Still checking.", SCORES]


SAM = """---
kind: person
name: Sam Cole
handles: [sam@acme.com]
updated: 2026-11-07
---

# Sam Cole

Uncertainties: none.
"""
DELETED = "Done: Sam Cole's page is gone from your Rolodex."


def _woken_reply(rpc: Rpc, session: str) -> list[Json]:
    """Every event until the woken run's reply in `session` completes."""
    events: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        events.extend(rpc.received())
        if any(e["type"] == "message.complete" and e.get("session_id") == session for e in events):
            return events
        time.sleep(0.05)
    raise AssertionError(f"Atlas didn't reply in the chat within {HANG_GUARD:.0f}s")


def test_a_cards_wake_that_writes_its_reply_as_words_is_reminded_and_sends_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # L-03 (run 2026-11-07-15-44-33-60327): woken by Allow on a Rolodex delete, Atlas wrote
    # "Done — Sam Cole's page is gone…" as plain words, delivered only by the fallback.
    write([Change("people/sam-cole.md", SAM)], by="atlas", why="reading")
    forget = {
        "action": "forget",
        "pages": ["people/sam-cole.md"],
        "why": "the user's ask",
        "users_word": "Delete Sam Cole from my Rolodex",
    }
    fake_openai.reply(ToolCall("UpdateRolodex", forget), when=_chat)
    fake_openai.reply("It waits for your Allow.", when=_chat)
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Delete Sam Cole from my Rolodex")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    asked, unsent = len(fake_openai.requests), _unsent_answers()
    fake_openai.reply(DELETED, when=_chat)
    fake_openai.reply(send(DELETED, end_turn=True), when=_chat)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    woken = _woken_reply(rpc, session)

    wake = [body for body in fake_openai.requests[asked:] if _chat(body)]
    told = [UNSENT_WAKE_REPLY in json.dumps(body["input"], ensure_ascii=False) for body in wake]
    assert told == [False, True]
    assert _sent(woken) == [DELETED]
    assert _shown(rpc, session) == [DELETED]
    assert _unsent_answers() == unsent
    assert read("people/sam-cole.md") is None


# The F1 chat (run 72d03f1c, 2026-11-07): the race time went out without end_turn, then the
# correction was written as plain words straight after it, with no work between.
FIRST_TIME = "It's the São Paulo Grand Prix: lights out at 5:00 PM IST today."
CORRECTION = "Quick correction on that time: lights out is 2:00 PM local, which is 22:30 IST."


def _told_nobody_saw(body: Json) -> bool:
    return "Nobody saw that text" in json.dumps(body["input"], ensure_ascii=False)


def test_a_correction_written_straight_after_a_message_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send(FIRST_TIME), when=_chat)
    fake_openai.reply(CORRECTION, when=_chat)
    fake_openai.reply(send(CORRECTION, end_turn=True), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Which F1 grand prix is on today?")

    calls = [body for body in fake_openai.requests if _chat(body)]
    assert [_told_nobody_saw(body) for body in calls] == [False, False, True]
    assert _sent(events) == [FIRST_TIME, CORRECTION]
    assert _shown(rpc, session) == [FIRST_TIME, CORRECTION]
    assert _unsent_answers() == 0


def test_a_closing_note_written_again_after_the_reminder_stays_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send(SCORES), when=_chat)
    fake_openai.reply("Sent the summary above.", when=_chat)
    fake_openai.reply("Sent the summary above.", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Score my deals.")

    calls = [body for body in fake_openai.requests if _chat(body)]
    assert [_told_nobody_saw(body) for body in calls] == [False, False, True]
    assert _sent(events) == [SCORES]
    assert _unsent_answers() == 0


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return _chat(body) and not _child(body)


def _parent_told(body: Json) -> bool:
    return _parent(body) and _told_nobody_saw(body)


def _every_message(rpc: Rpc, session_id: str) -> list[str]:
    replies = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [part["content"] for r in replies for part in r["parts"] if part["kind"] == "message"]


STARTED = "On it: researching Acme now."
RESEARCH = ToolCall(
    "Task", {"subagent_type": "executor", "description": "Acme research", "prompt": "Research Acme"}
)
FOUND = "Acme sells widgets to mid-market banks."
TOMORROW = "Tomorrow: 10:00 Acme renewal call, 14:00 Globex demo."
CALENDAR = ToolCall("SearchPastChats", {"query": "meetings tomorrow"})


def _waits_on_helpers(rpc: Rpc, session: str) -> bool:
    [job] = [
        task
        for task in rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
        if not task["parent_id"]
    ]
    return job["status"] == "waiting" and job["wait_reason"] == "children"


@pytest.mark.parametrize("looked_up", [False, True], ids=["straight-after", "after-a-lookup"])
@pytest.mark.parametrize("then", ["Waiting on the research run to come back.", ""])
def test_a_turn_that_ends_on_its_helpers_says_nothing_about_waiting(
    fake_openai: FakeOpenAI, rpc: Rpc, looked_up: bool, then: str
) -> None:
    # The Nike chat (2026-11-09 10:05) and the live server's research chat: told their words
    # reached nobody, Atlas wrote "Waiting on the price research — nothing to report yet." and
    # "Waiting on the research run to come back.", and each went out.
    researching = Hold()
    fake_openai.reply(researching, FOUND, when=_child)
    fake_openai.reply(send(STARTED), RESEARCH, when=_parent)
    if looked_up:
        fake_openai.reply(CALENDAR, when=_parent)
    fake_openai.reply("The research is running; I'll send it when it lands.", when=_parent)
    fake_openai.reply(then, when=_parent_told)
    fake_openai.fallback_reply(send(FOUND, end_turn=True), when=_parent)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Research Acme for me")

    assert _sent(events) == [STARTED]
    told = [body for body in fake_openai.requests if _parent_told(body)]
    assert len(told) == 1
    assert "wake you when they finish" in json.dumps(told[0]["input"], ensure_ascii=False)
    assert _waits_on_helpers(rpc, session)
    researching.release()
    assert _sent(_woken_reply(rpc, session)) == [FOUND]
    assert _every_message(rpc, session) == [STARTED, FOUND]


def _started(rpc: Rpc, fake_openai: FakeOpenAI, researching: Hold) -> str:
    """A chat whose turn started Acme's research, told the user and ended on it."""
    fake_openai.reply(researching, FOUND, when=_child)
    fake_openai.reply(send(STARTED), RESEARCH, when=_parent)
    fake_openai.reply(send("I'll send it once it's in.", end_turn=True), when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme for me")
    return session


def test_a_result_a_wake_wrote_as_words_is_reminded_and_sent_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The Nike chat's answer came as plain words in the run its helper's report woke.
    researching = Hold()
    session = _started(rpc, fake_openai, researching)
    asked = len(fake_openai.requests)
    fake_openai.reply(FOUND, when=_parent)
    fake_openai.reply(send(FOUND, end_turn=True), when=_parent_told)

    researching.release()
    woken = _woken_reply(rpc, session)

    wake = [body for body in fake_openai.requests[asked:] if _parent(body)]
    assert [_told_nobody_saw(body) for body in wake] == [False, True]
    assert _sent(woken) == [FOUND]
    assert _every_message(rpc, session) == [STARTED, "I'll send it once it's in.", FOUND]
    assert _unsent_answers() == 0


STAYS_QUIET = "Nothing further to add, so I'll stay quiet."


@pytest.mark.parametrize("then", [STAYS_QUIET, ""], ids=["same-words", "no-words"])
def test_a_note_a_woken_run_writes_to_itself_never_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, then: str
) -> None:
    # Verify runs 2026-11-16-10-22-33-50641 and 2026-11-11-05-58-10-22847: the run a helper's
    # report woke wrote it would stay quiet, and the user saw it.
    researching = Hold()
    session = _started(rpc, fake_openai, researching)
    fake_openai.reply(STAYS_QUIET, when=_parent)
    fake_openai.reply(then, when=_parent_told)

    researching.release()
    woken = _woken_reply(rpc, session)

    assert _sent(woken) == []
    assert _every_message(rpc, session) == [STARTED, "I'll send it once it's in."]


# Words a turn ends on while its helpers work stay private only when nothing but the helpers came
# after its latest message: an answer from other work, an answer to a message the user sent into
# the run, a correction, and a woken run's result sent once it is told all still reach the user.


def _ends_the_wait(fake_openai: FakeOpenAI, rpc: Rpc, session: str, researching: Hold) -> None:
    """Let the held research finish and its report wake the chat, which sends it."""
    fake_openai.fallback_reply(send(FOUND, end_turn=True), when=_parent)
    researching.release()
    _woken_reply(rpc, session)


def test_an_answer_from_other_work_while_helpers_run_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    researching = Hold()
    fake_openai.reply(researching, FOUND, when=_child)
    fake_openai.reply(send(STARTED), RESEARCH, when=_parent)
    fake_openai.reply(CALENDAR, when=_parent)
    fake_openai.reply(TOMORROW, when=_parent)
    fake_openai.reply(send(TOMORROW, end_turn=True), when=_parent_told)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Research Acme, and what's on my calendar tomorrow?")

    assert _sent(events) == [STARTED, TOMORROW]
    _ends_the_wait(fake_openai, rpc, session, researching)


def test_an_answer_to_a_message_sent_into_the_run_while_helpers_run_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    researching, writing = Hold(), Hold()
    fake_openai.reply(researching, FOUND, when=_child)
    fake_openai.reply(send(STARTED), RESEARCH, when=_parent)
    fake_openai.reply(writing, "The research is running.", when=_parent)
    fake_openai.reply(TOMORROW, when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme for me"})
    writing.wait_reached()

    correct_while_held(rpc, session, "also, when's my next meeting?", writing, handed)
    events = rpc.events_until_complete(session_id=session)

    assert _sent(events) == [STARTED, TOMORROW]
    _ends_the_wait(fake_openai, rpc, session, researching)


GUESS = "Lights out is at 5:00 PM IST; I'm double-checking the time."
CHECK = ToolCall(
    "Task", {"subagent_type": "executor", "description": "Race time", "prompt": "Check the time"}
)


def test_a_correction_written_after_starting_a_helper_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    checking = Hold()
    fake_openai.reply(checking, "22:30 IST.", when=_child)
    fake_openai.reply(send(GUESS), CHECK, when=_parent)
    fake_openai.reply(CORRECTION, when=_parent)
    fake_openai.reply(send(CORRECTION, end_turn=True), when=_parent_told)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Which F1 grand prix is on today?")

    assert _sent(events) == [GUESS, CORRECTION]
    _ends_the_wait(fake_openai, rpc, session, checking)


GLOBEX = ToolCall(
    "Task",
    {"subagent_type": "executor", "description": "Globex research", "prompt": "Research Globex"},
)
TABLE = "| Firm | Focus |\n|---|---|\n| Acme | widgets for mid-market banks |"


def _globex_child(body: Json) -> bool:
    return _child(body) and "Research Globex" in prompt_sent(body)


def test_a_woken_runs_result_reaches_the_user_while_a_sibling_helper_works(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme, globex = Hold(), Hold()
    fake_openai.reply(globex, "Globex sells gadgets.", when=_globex_child)
    fake_openai.reply(acme, FOUND, when=_child)
    fake_openai.reply(send("On it: researching Acme and Globex."), RESEARCH, GLOBEX, when=_parent)
    fake_openai.reply(send("I'll send each as it lands.", end_turn=True), when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme and Globex for me")
    fake_openai.reply(send("Acme's in, pulling it together."), CALENDAR, when=_parent)
    fake_openai.reply(TABLE, when=_parent)
    fake_openai.reply(send(TABLE, end_turn=True), when=_parent_told)

    acme.release()
    woken = _woken_reply(rpc, session)

    assert _sent(woken) == ["Acme's in, pulling it together.", TABLE]
    assert _unsent_answers() == 0
    _ends_the_wait(fake_openai, rpc, session, globex)
