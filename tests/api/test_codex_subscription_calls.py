"""The calls Atlas makes beside a run (a chat's title, a summary, Auto Review, a side model's
answer) on the user's ChatGPT subscription
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import json
import time
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest

from atlas import config, paths
from atlas.harness import auto_review, codex_program, codex_subscription
from atlas.harness.auto_review import (
    ANSWER_TOOL,
    Excerpt,
    ProposedAction,
    ReviewFailed,
    RuleSentences,
    Verdict,
)
from atlas.harness.codex_subscription import NEEDS_A_KEY
from atlas.harness.openai_transport import (
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    OutputSchema,
)
from atlas.harness.titles import TITLE_PROMPT
from atlas.pictures import Picture
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.api.rpc import Rpc
from tests.fakes.fake_codex import Call, FakeCodex, Started, Step, reviewing
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import blocked
from tests.fakes.side_calls import is_auto_review_call, is_title_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

TITLE = "Dana at Acme"
ROUTINE: Json = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}
REASON = "This starts work the user never asked for."


def _titling(call: Started) -> bool:
    return call.instructions == TITLE_PROMPT


def _said(content: str) -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, "call_send")


def _title_of(rpc: Rpc, session: str) -> str:
    return next(s["title"] for s in rpc.call("session.list")["sessions"] if s["id"] == session)


def _until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline, "it did not happen in time"
        time.sleep(0.01)


def _reply(request: ModelRequest) -> ModelReply:
    transport = OpenAITransport(None, model=config.language_model().model, profile="dana")
    return asyncio.run(transport.reply(request))


def _closed_everywhere(schema: Json) -> bool:
    properties: dict[str, Json] = schema.get("properties") or {}
    if properties:
        closed = schema.get("additionalProperties") is False
        if not closed or set(schema.get("required") or []) != set(properties):
            return False
        for value in properties.values():
            shapes: list[Json] = value.get("anyOf", [value])
            if not all(_closed_everywhere(shape) for shape in shapes):
                return False
    items: Json | None = schema.get("items")
    return _closed_everywhere(items) if items else True


def test_a_chat_gets_its_title_from_codex_with_no_tools_and_no_key(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    fake_codex.answer(json.dumps({"title": TITLE}), when=_titling)
    fake_codex.turn(Step(_said("Dana runs the pilot at Acme.")))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana at Acme?")

    _until(lambda: _title_of(rpc, session) == TITLE)
    [title] = [call for call in fake_codex.calls if _titling(call)]
    assert "Who is Dana at Acme?" in title.prompt
    assert title.tools == [] and title.thread is not None
    assert (title.thread["sandbox"], title.thread["approvalPolicy"]) == ("read-only", "never")
    assert "OPENAI_API_KEY" not in title.env
    assert not any(is_title_call(body) for body in fake_openai.side_requests)
    with closing(connect()) as database:
        kept = database.execute(
            "SELECT model, input_tokens, output_tokens, cost_usd FROM usage WHERE task = 'title'"
        ).fetchall()
    assert kept == [(codex_program.MODEL, 400, 12, 0.0)], "the user's plan pays for it"
    assert events[-1]["payload"]["status"] == "complete"


def test_a_call_that_asks_for_json_gets_codexs_json(fake_codex: FakeCodex) -> None:
    fake_codex.answer('{"verdict": "yes"}')
    schema: Json = {
        "type": "object",
        "properties": {"verdict": {"type": "string", "enum": ["yes", "no"]}},
        "required": ["verdict"],
        "additionalProperties": False,
    }
    request = ModelRequest(
        "Say whether the message is about pricing.",
        [Message("user", "Acme raised its prices.")],
        "low",
        100,
        output=OutputSchema("routine_about", schema),
        cache_scope="routine_about",
        runs_own=False,
    )

    reply = _reply(request)

    assert json.loads(reply.text) == {"verdict": "yes"}
    [call] = fake_codex.calls
    assert call.output_schema == schema, "a strict schema goes as it is"
    assert call.prompt == "Acme raised its prices."
    assert call.instructions == "Say whether the message is about pricing."


def test_auto_reviews_answer_tool_goes_strict_and_comes_back_as_its_call(
    fake_codex: FakeCodex,
) -> None:
    required: Json = {
        "blocked_effect": "none",
        "outbound_authorization": "not_outbound",
        "reason": "A read of the user's own Rolodex.",
        "action_description": "Search the Rolodex for Dana",
        "decision": "ALLOW",
    }
    fake_codex.answer(json.dumps({**required, "who_sees_it": None, "send_concern": None}))
    request = ModelRequest(
        auto_review.INSTRUCTIONS,
        [Message("user", "SearchRolodex for Dana")],
        "low",
        200,
        tools=[ANSWER_TOOL],
        cache_scope="auto_review",
        runs_own=False,
    )

    reply = _reply(request)

    [call] = fake_codex.calls
    assert call.output_schema is not None and _closed_everywhere(call.output_schema)
    [answered] = reply.tool_calls
    assert answered.name == ANSWER_TOOL["name"]
    assert json.loads(answered.arguments) == required


def test_codex_failing_a_call_fails_it_as_a_model_error(fake_codex: FakeCodex) -> None:
    fake_codex.answer(None)
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with pytest.raises(ModelError) as failed:
        _reply(request)

    assert not isinstance(failed.value, ModelNotSetUp) and not failed.value.retryable


def test_a_call_on_codex_signed_out_says_run_codex_login(fake_codex: FakeCodex) -> None:
    fake_codex.account = None
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with pytest.raises(ModelNotSetUp, match="Run `codex login` once") as failed:
        _reply(request)

    assert fake_codex.calls == []
    assert failed.value.failure == "your_key"
    assert str(failed.value).startswith("Atlas can't use your ChatGPT subscription: ")


def test_a_look_at_a_picture_runs_on_codex_with_the_image_input(fake_codex: FakeCodex) -> None:
    fake_codex.answer("A green Play button.")
    request = ModelRequest(
        "Describe the picture.",
        [Message("user", "What is this?")],
        "low",
        200,
        picture=Picture("image/png", "iVBORw0KGgo="),
        cache_scope="vision",
        runs_own=False,
    )

    reply = _reply(request)

    assert reply.text == "A green Play button."
    assert len(fake_codex.calls) == 1
    assert fake_codex.calls[0].inputs[1] == {
        "type": "image",
        "url": "data:image/png;base64,iVBORw0KGgo=",
    }
    assert NEEDS_A_KEY.startswith("On your ChatGPT subscription")


def test_choosing_the_plan_in_settings_sends_the_next_review_to_codex_with_no_restart(
    fake_codex: FakeCodex,
) -> None:
    config.save_line("model", "null")
    verdict = blocked(REASON, "Let Atlas set up its own work").arguments
    assert isinstance(verdict, dict)
    fake_codex.answer(json.dumps(verdict), when=reviewing)
    action = ProposedAction(
        "UpdateRoutine", ROUTINE, "binding", None, "Create or change a routine."
    )
    excerpt = Excerpt(
        user_messages=("Keep an eye on Acme",), question_answers=(), atlas_messages=()
    )
    rules = RuleSentences(allow_automatically=(), ask_first=())
    with closing(connect()) as database:
        reviewer = auto_review.reviewer(None, database)
        before = asyncio.run(auto_review.check(reviewer, action, excerpt, rules))
        model_keys.choose_subscription(database, "chatgpt", now=time.time())
        after = asyncio.run(auto_review.check(reviewer, action, excerpt, rules))

    assert isinstance(before, ReviewFailed), "with no key and no plan a review fails to a card"
    assert isinstance(after, Verdict) and after.decision == "BLOCK"
    assert after.reason == REASON
    assert len([call for call in fake_codex.calls if reviewing(call)]) == 1


def test_an_action_auto_review_blocks_on_codex_becomes_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    verdict = blocked(REASON, "Let Atlas set up its own work").arguments
    assert isinstance(verdict, dict)
    fake_codex.answer(json.dumps(verdict), when=reviewing)
    fake_codex.answer(json.dumps(verdict), when=reviewing)
    retry = {**ROUTINE, "request_approval": True, "block_reason": REASON}
    fake_codex.turn(
        Step(Call("UpdateRoutine", ROUTINE, "call_first")),
        Step(Call("UpdateRoutine", retry, "call_retry")),
        Step(_said("It waits for your Allow.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    reviews = [call for call in fake_codex.calls if reviewing(call)]
    assert len(reviews) == 2
    review = reviews[0]
    assert review.output_schema is not None
    assert "blocked_effect" in json.dumps(review.output_schema)
    assert "UpdateRoutine" in review.prompt
    assert not any(is_auto_review_call(body) for body in fake_openai.side_requests)
    assert rpc.call("routine.list")["routines"] == []


def test_a_review_codex_cant_answer_refuses_without_a_card(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.answer(None, when=reviewing)
    fake_codex.turn(
        Step(Call("UpdateRoutine", ROUTINE, "call_first")),
        Step(_said("The review failed, so nothing was saved.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    assert [e for e in events if e["type"] == "approval.request"] == []
    assert len([call for call in fake_codex.calls if reviewing(call)]) == 1
    assert rpc.call("routine.list")["routines"] == []


def test_a_codex_atlas_wasnt_checked_with_says_to_report_trouble_with_a_debug_report() -> None:
    note = codex_program.version_note("0.0.1")

    assert note is not None
    assert "Help › Save a debug report…" in note
    assert "tell us" not in note
    assert codex_program.version_note(codex_program.KNOWN_GOOD) is None


def test_a_call_on_the_account_for_atlas_alone_signed_out_says_sign_in_again_from_settings(
    fake_codex: FakeCodex,
) -> None:
    paths.plan_sign_in_dir("chatgpt").mkdir(parents=True, mode=0o700)
    fake_codex.for_atlas = ("sam@example.com", "plus")
    fake_codex.signed_out_mid_turn = True
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with closing(connect()) as database:
        model_keys.choose_subscription(database, "chatgpt", sign_in="atlas", now=time.time())
        transport = OpenAITransport(
            None, model=config.language_model().model, profile="dana", database=database
        )
        with pytest.raises(ModelNotSetUp) as failed:
            asyncio.run(transport.reply(request))

    assert str(failed.value) == codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]


def test_a_call_on_the_account_for_atlas_alone_with_its_program_gone_says_sign_in_in_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.plan_sign_in_dir("chatgpt").mkdir(parents=True, mode=0o700)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(codex_subscription, "INSTALL_PLACES", ())
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with closing(connect()) as database:
        model_keys.choose_subscription(database, "chatgpt", sign_in="atlas", now=time.time())
        transport = OpenAITransport(
            None, model=config.language_model().model, profile="dana", database=database
        )
        with pytest.raises(ModelNotSetUp) as failed:
            asyncio.run(transport.reply(request))

    assert str(failed.value) == codex_subscription.SIGN_IN_WORDS["atlas-not-installed"]


def test_side_calls_also_disable_user_codex_mcp_servers_and_plugins(
    fake_codex: FakeCodex,
) -> None:
    fake_codex.config_mcp_servers = {"node_repl": {"command": "/bin/false"}}
    fake_codex.config_plugins = {"chrome@openai-bundled": {"enabled": True}}
    fake_codex.answer("Cheapest flight")
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    reply = _reply(request)

    assert reply.text == "Cheapest flight"
    [call] = fake_codex.calls
    assert call.thread is not None
    assert call.thread["config"] == {
        "mcp_servers": {"node_repl": {"enabled": False}},
        "plugins": {"chrome@openai-bundled": {"enabled": False}},
    }
