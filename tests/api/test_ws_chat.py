"""Chat over /ws: a session's runs, what each sends to OpenAI, and the submits that are refused."""

import getpass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.api.app import create_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, conversation, prompt_sent

# A run's usage when the fake reports its default 100 input and 20 output tokens:
# 100 × $0.10/M + 20 × $0.50/M = $0.00002. tests/api/test_ws_usage.py covers usage itself.
FAKE_USAGE = {
    "input_tokens": 100,
    "cached_tokens": 0,
    "cache_write_tokens": 0,
    "output_tokens": 20,
    "reasoning_tokens": 0,
    "cost_usd": 0.00002,
}
NO_USAGE = {**FAKE_USAGE, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}


def test_session_create_returns_an_id_and_stores_nothing(rpc: Rpc) -> None:
    result = rpc.call("session.create")

    assert set(result) == {"session_id", "epoch"}
    assert rpc.call("session.list")["sessions"] == []
    with pytest.raises(RpcError) as not_stored:
        rpc.call("session.history", {"session_id": result["session_id"]})
    assert not_stored.value.code == 4004


def test_a_submitted_message_gets_atlas_s_message_then_completes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A chat's run talks through SendToUser; words it ends on unsent are sent for it, whole.
    fake_openai.reply(Reasoning("enc-1"), "Hel", "lo")
    session_id = rpc.call("session.create")["session_id"]

    accepted = rpc.call("prompt.submit", {"session_id": session_id, "text": "Hi"})
    events = rpc.events_until_complete()

    assert accepted == {"status": "streaming", "message_id": 1}
    assert events == [
        {
            "type": "message.sent",
            "session_id": session_id,
            "seq": 1,
            "payload": {
                "tool_call_id": None,
                "type": "text",
                "content": "Hello",
                "images": [],
                "attachment": None,
                "voice_memo": False,
                "cards_at": None,
                "coding_jobs": [],
            },
        },
        {
            "type": "message.complete",
            "session_id": session_id,
            "seq": 2,
            "payload": {
                "status": "complete",
                "text": "Hello",
                "error": None,
                "reason": None,
                "held": False,
                "usage": FAKE_USAGE,
                "acted": False,
                "checked_in": False,
                "to_type": None,
                "before_steps": False,
                "call_ids": [],
            },
        },
    ]


def test_the_first_submit_stores_the_session_and_both_messages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Hello")
    session_id = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session_id, "text": "Hi"})
    rpc.events_until_complete()

    # Listed among the rep's chat sessions; the reasoning is stored too, and resent with the
    # history (test_a_second_message_resends_the_frozen_prompt_and_the_whole_history).
    listed = rpc.call("session.list")["sessions"]
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [entry["id"] for entry in listed] == [session_id]
    assert [(m["role"], m["text"]) for m in history] == [("rep", "Hi"), ("atlas", "Hello")]


def test_the_request_names_the_model_effort_privacy_and_output_limit(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    request = fake_openai.requests[0]
    sent = ("model", "reasoning", "store", "include", "max_output_tokens", "stream")
    assert {key: request[key] for key in sent} == {
        "model": "gpt-6-luna",
        # The summaries of its thinking the step line shows (models.yaml reasoning_summary).
        "reasoning": {"effort": "high", "summary": "auto"},
        "store": False,
        "include": ["reasoning.encrypted_content"],
        # A 16,000-token answer budget plus 16,000 tokens of reasoning headroom.
        "max_output_tokens": 32_000,
        "stream": True,
    }


def test_the_prompt_cache_key_is_the_profile_named_in_the_profile_config_and_the_session(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("profile: dana\n")
    fake_openai.reply("Hello")

    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "Hi")

    assert fake_openai.requests[0]["prompt_cache_key"] == f"dana:{session_id}"


def test_without_a_profile_name_the_prompt_cache_key_starts_with_the_os_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    assert fake_openai.requests[0]["prompt_cache_key"] == f"{getpass.getuser()}:{session_id}"


def test_the_first_system_prompt_opens_with_safety_and_names_the_start_date_and_model(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    instructions: str = prompt_sent(fake_openai.requests[0])
    assert instructions.startswith("PRIORITY: refuse remotely objectionable")
    assert "## Who you are\nYou are Atlas, a warm, concise desktop assistant." in instructions
    # The last line of Time (v2's chat prompt), then the day it started first in the session
    # context, and no model named, as in Grok Bot.
    assert (
        "parroting it back.\nThe current date and time are on the [Now: …] line of each message."
        "\n\n"
    ) in instructions
    assert (
        "\nConversation started: Friday, October 09, 2026 (UTC; the user's timezone is unknown)."
        "\n\n"
    ) in instructions
    assert "Model:" not in instructions


def test_a_second_message_resends_the_frozen_prompt_and_the_whole_history(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Hello")
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    clock.now = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)

    rpc.submit(session_id, "And Acme?")

    first, second = fake_openai.requests
    assert (
        prompt_sent(second).split("[CURRENT TASK]")[0]
        == prompt_sent(first).split("[CURRENT TASK]")[0]
    )
    assert "Friday, October 09, 2026" in prompt_sent(second)
    unknown_zone = "(UTC; the user's timezone is unknown)"
    assert [_summary(item) for item in conversation(second)] == [
        ("user", f"Hi\n\n[Now: Friday, October 09, 2026, 15:00 {unknown_zone}]"),
        ("reasoning", "enc-1"),
        ("assistant", "Hello"),
        ("user", f"And Acme?\n\n[Now: Monday, October 12, 2026, 09:00 {unknown_zone}]"),
    ]


def _summary(item: dict[str, Any]) -> tuple[str, str]:
    if item["type"] == "reasoning":
        return "reasoning", item["encrypted_content"]
    return item["role"], item["content"]


def test_an_openai_error_ends_the_run_with_a_readable_error_and_the_rep_can_retry(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.fail(500)
    fake_openai.reply("Hello")
    session_id = rpc.call("session.create")["session_id"]

    failed = rpc.submit(session_id, "Hi")
    retried = rpc.submit(session_id, "Hi")

    assert [(event["seq"], event["payload"]) for event in failed] == [
        (
            1,
            {
                "status": "yielded",
                "text": "",
                "error": None,
                "reason": None,
                "held": False,
                "usage": NO_USAGE,
                "acted": False,
                "checked_in": False,
                "to_type": None,
                "before_steps": False,
                "call_ids": [],
            },
        ),
    ]
    assert retried[-1]["payload"] == {
        "status": "complete",
        "text": "Hello",
        "error": None,
        "reason": None,
        "held": False,
        "usage": FAKE_USAGE,
        "acted": False,
        "checked_in": False,
        "to_type": None,
        "before_steps": False,
        "call_ids": [],
    }


def test_a_request_with_a_param_the_contract_does_not_name_is_rejected(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as rejected:
        rpc.call("session.create", {"title": "Acme renewal"})

    assert rejected.value.code == -32602


def test_a_submit_to_a_session_no_client_opened_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("prompt.submit", {"session_id": "never-created", "text": "Hi"})

    assert refused.value.code == 4004


def test_on_atlass_plan_without_an_openai_key_a_run_ends_with_an_error_saying_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    on_atlass_plan = {"x-atlas-plan": "atlas-key"}

    with (
        rep_client(create_app()) as client,
        client.websocket_connect("/ws", headers=on_atlass_plan) as socket,
    ):
        rpc = Rpc(socket)
        events = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert events[-1]["payload"] == {
        "status": "error",
        "text": "",
        "error": (
            "Atlas's model isn't set up on its server yet. "
            "That's on our side, not something you did."
        ),
        "reason": "model_off",
        "held": True,
        "usage": NO_USAGE,
        "acted": False,
        "checked_in": False,
        "to_type": None,
        "before_steps": False,
        "call_ids": [],
    }


def test_a_ping_is_answered_even_while_a_reply_is_streaming(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Hel", hold, "lo")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Hi"})
    hold.wait_reached()

    pong = rpc.call("ping")
    hold.release()
    rest = rpc.events_until_complete()

    assert pong == {}
    assert rest[-1]["payload"]["text"] == "Hello"
