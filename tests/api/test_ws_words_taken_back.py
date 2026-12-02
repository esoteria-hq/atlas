"""Words a model call wrote and then gave up are taken back over /ws: the reply on screen, and
the reply so far a client joining mid-run reads, never shows them before the words that replace
them."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def _said(events: list[Json]) -> list[tuple[str, str]]:
    return [
        (event["type"], event["payload"]["text"])
        for event in events
        if event["type"] in ("message.delta", "message.retract")
    ]


def test_words_cut_off_at_the_output_limit_are_taken_back_before_the_reply_asked_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")
    fake_openai.reply("Acme renews in March.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert _said(events) == [
        ("message.delta", "Acme renews in"),
        ("message.retract", "Acme renews in"),
        ("message.delta", "Acme renews in March."),
    ]
    assert events[-1]["payload"]["text"] == "Acme renews in March."


def test_a_client_joining_after_words_were_taken_back_reads_only_the_words_since(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")
    fake_openai.reply("Acme ", hold, "renews in March.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": session})
    hold.release()
    rpc.events_until_complete()

    assert (joined["inflight"]["text"], joined["inflight"]["parts"]) == (
        "Acme ",
        [{"kind": "text", "text": "Acme "}],
    )


def test_words_of_a_call_tried_again_later_are_taken_back_before_the_run_yields(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in", cut=True)
    fake_openai.reply("Acme renews in March.")
    session = rpc.call("session.create")["session_id"]

    yielded = rpc.submit(session, "When does Acme renew?")
    clock.now += timedelta(seconds=6)
    later = rpc.events_until_complete()

    assert yielded[-1]["payload"]["status"] == "yielded"
    assert _said(yielded) == [
        ("message.delta", "Acme renews in"),
        ("message.retract", "Acme renews in"),
    ]
    assert _said(later) == [("message.delta", "Acme renews in March.")]
