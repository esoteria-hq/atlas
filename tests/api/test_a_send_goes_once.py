"""A send goes once (.scratch/one-send-one-key/issues/03): two Wake-ups of Atlas's own, each
answering Priya's text with the same words under Text anyone without asking, text her once. The
second reads the conversation with the first's text in it, and still answers Priya's message, so
its send repeats the first, which the action decision answers when its card is made: it reads as
already done, naming the text that went, and its card is forgotten unseen. The user's own Run now
is their ask: pressed twice, it texts her twice."""

import json
import time
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store import approvals
from atlas.store.db import connect
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_routine_cards import wait_for_card
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

PRIYA = "+15551234567"
WITH_PRIYA = {
    "chat_id": "42",
    "name": "Priya Rao",
    "group": False,
    "people": [PRIYA],
    "service": "iMessage",
}
WORDS = "Running ten minutes late."
ASKED = {
    "chat_id": "42",
    "chat": PRIYA,
    "group": False,
    "sender": PRIYA,
    "from_me": False,
    "sent": "2026-10-09T09:00:00.000Z",
    "service": "iMessage",
    "text": "Where are you?",
}
# The text that went, the conversation's newest once it did: the user's own.
WENT = {**ASKED, "sender": "me", "from_me": True, "sent": "2026-10-09T09:01:00.000Z", "text": WORDS}


def _texting_priya(fake_openai: FakeOpenAI, call: str) -> None:
    """The next run's model texts Priya `WORDS`, then ends."""
    fake_openai.reply(ToolCall("SendIMessage", {"person": PRIYA, "body": WORDS}, call_id=call))
    fake_openai.reply("Texted Priya.")


def _read_the_conversation(mac: FakeMac, *messages: Json) -> None:
    """The Mac answers the read with the conversation's newest texts, as many as it asks for."""
    ask = mac.next_ask()
    assert ask["method"] == "imessage.read"
    shown = list(messages)[: ask["params"]["limit"]]
    more = len(messages) > len(shown)
    mac.answer(ask, {"conversation": WITH_PRIYA, "messages": shown, "more": more})


def _texted(mac: FakeMac) -> None:
    ask = mac.next_ask()
    assert (ask["method"], ask["params"]["text"]) == ("imessage.send", WORDS)
    mac.answer(ask, {"sent_to": PRIYA})


def _finished(runs: int) -> None:
    """Once `runs` Wake-ups have ended."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        with closing(connect()) as database:
            ended = database.execute(
                "SELECT status FROM tasks WHERE trigger='event' AND parent_id IS NULL"
            ).fetchall()
        if sum(status in {"completed", "failed", "stopped"} for (status,) in ended) >= runs:
            return
        assert time.monotonic() < deadline, ended
        time.sleep(0.02)


def _output(fake_openai: FakeOpenAI, call: str) -> Json:
    return json.loads(result_item(fake_openai, call)["output"])


def _texts() -> list[approvals.Card]:
    with closing(connect()) as database:
        return [card for card in approvals.recent_actions(database) if card.kind == "imessage.send"]


def test_two_wake_ups_answering_priyas_text_text_her_once(
    client: TestClient, rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    rpc.call("text_sends.without_asking", {"on": True})
    ambient(rpc, browser)

    with mac_on_the_line(client, "imessage") as mac:
        _texting_priya(fake_openai, "call-1")
        assert post(browser, body(when=time.time()), delivery="one").status_code == 200
        _read_the_conversation(mac, ASKED)
        _texted(mac)
        _finished(1)
        assert _output(fake_openai, "call-1")["status"] == "sent"
        [went] = _texts()

        _texting_priya(fake_openai, "call-2")
        assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
        # Its text is the newest now; Priya's question is still what it answers.
        _read_the_conversation(mac, WENT, ASKED)
        # Nothing more is asked of the Mac: the text went once.
        assert mac.asks_nothing_for(2.0)
        _finished(2)

    skipped = _output(fake_openai, "call-2")
    assert skipped["message"] == "Already done: “Text to Priya Rao” went, so it wasn't sent again."
    assert skipped["repeats"] == went.id
    assert [card.status for card in _texts()] == ["sent"]


def test_the_users_run_now_pressed_twice_texts_her_twice(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("text_sends.without_asking", {"on": True})
    routine = rpc.call(
        "routine.save",
        {
            "name": "Running late",
            "instruction": "Tell Priya I'm running late",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]

    with mac_on_the_line(client, "imessage") as mac:
        for call, newest in (("call-1", [ASKED]), ("call-2", [WENT, ASKED])):
            _texting_priya(fake_openai, call)
            task = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
            _read_the_conversation(mac, *newest)
            _texted(mac)
            wait_for_card(rpc, task, "completed")

    assert [card.status for card in _texts()] == ["sent", "sent"]
