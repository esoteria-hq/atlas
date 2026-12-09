"""SendToUser text streams live as the model writes its arguments, then finalizes on ToolComplete
or retracts if cancelled, failed, or non-text."""

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall


def test_send_to_user_streams_text_deltas_before_the_model_call_finishes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            call_id="send-1",
            chunks=('{"content": "Checking ', hold, 'Acme now.", "end_turn": true}'),
        )
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()

    first = rpc.event()
    assert first["type"] == "message.sent_delta"
    assert first["payload"] == {"tool_call_id": "send-1", "text": "Checking "}

    snapshot = rpc.call("session.resume", {"session_id": session})["inflight"]
    assert len(snapshot["parts"]) == 1
    assert snapshot["parts"][0]["kind"] == "message"
    assert snapshot["parts"][0]["tool_call_id"] == "send-1"
    assert snapshot["parts"][0]["content"] == "Checking "

    hold.release()
    rest = rpc.events_until_complete(session_id=session)

    deltas = [e["payload"] for e in rest if e["type"] == "message.sent_delta"]
    assert deltas == [{"tool_call_id": "send-1", "text": "Acme now."}]
    [final] = [e["payload"] for e in rest if e["type"] == "message.sent"]
    assert final["tool_call_id"] == "send-1"
    assert final["content"] == "Checking Acme now."
    assert not any(e["type"] == "message.sent_retract" for e in rest)


def test_a_stop_mid_send_retracts_the_streamed_bubble(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold = Hold()
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            call_id="send-cut",
            chunks=('{"content": "Halfway ', hold, 'there", "end_turn": true}'),
        )
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Status?"})
    hold.wait_reached()
    assert rpc.event()["type"] == "message.sent_delta"

    rpc.call("session.interrupt", {"session_id": session})
    rest = rpc.events_until_complete(session_id=session)
    hold.release()

    retracts = [e["payload"] for e in rest if e["type"] == "message.sent_retract"]
    assert retracts == [{"tool_call_id": "send-cut"}]
    assert not any(e["type"] == "message.sent" for e in rest)
    assert rest[-1]["payload"]["status"] == "interrupted"


def test_widget_send_to_user_emits_no_text_deltas(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "widget",
                "widget": {
                    "prompt": "Which account?",
                    "options": [{"label": "Acme"}, {"label": "Globex"}],
                },
                "end_turn": True,
            },
            call_id="send-widget",
        )
    )
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send the update")

    assert not any(e["type"] == "message.sent_delta" for e in events)
    assert any(e["type"] == "questions.asked" for e in events)


def test_a_correction_mid_send_retracts_the_streamed_bubble_and_redirects(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            call_id="send-old",
            chunks=('{"content": "Checking Acme ', hold, 'now.", "end_turn": true}'),
        )
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Checking Globex first.", "end_turn": True}, "send-new")
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()
    assert rpc.event()["type"] == "message.sent_delta"

    answer = rpc.call("prompt.submit", {"session_id": session, "text": "Globex first"})
    rest = rpc.events_until_complete(session_id=session)
    hold.release()

    assert answer["status"] == "redirected"
    assert [e["payload"] for e in rest if e["type"] == "message.sent_retract"] == [
        {"tool_call_id": "send-old"}
    ]
    assert [e["payload"]["content"] for e in rest if e["type"] == "message.sent"] == [
        "Checking Globex first."
    ]
