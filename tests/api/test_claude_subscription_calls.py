"""The calls Atlas makes beside a run (a chat's title, a summary, Auto Review, a side model's
answer) on the user's Claude subscription
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import asyncio
import json
import time
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest

from atlas import config, paths
from atlas.harness import auto_review, claude_subscription
from atlas.harness.auto_review import (
    Excerpt,
    ProposedAction,
    ReviewFailed,
    RuleSentences,
    Verdict,
)
from atlas.harness.claude_subscription import NEEDS_A_KEY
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
from tests.fakes.fake_claude import FakeClaude, Session, Step, Use, reviewing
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


def _titling(call: Session) -> bool:
    return call.instructions == TITLE_PROMPT


def _said(content: str) -> Use:
    return Use("mcp__atlas__SendToUser", {"content": content, "end_turn": True}, "toolu_send")


def _title_of(rpc: Rpc, session: str) -> str:
    return next(s["title"] for s in rpc.call("session.list")["sessions"] if s["id"] == session)


def _until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline, "it did not happen in time"
        time.sleep(0.01)


def _transport() -> OpenAITransport:
    return OpenAITransport(None, model=config.language_model().model, profile="dana")


def _reply(request: ModelRequest) -> ModelReply:
    return asyncio.run(_transport().reply(request))


def test_a_chat_gets_its_title_from_claude_with_no_tools_and_no_key(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    fake_claude.answer(json.dumps({"title": TITLE}), when=_titling)
    fake_claude.turn(Step(_said("Dana runs the pilot at Acme.")))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana at Acme?")

    _until(lambda: _title_of(rpc, session) == TITLE)
    [title] = [call for call in fake_claude.calls if _titling(call)]
    assert "Who is Dana at Acme?" in title.prompt
    options = title.options
    assert options.tools == [] and options.mcp_servers == {} and options.strict_mcp_config
    assert options.setting_sources == [] and options.env["ANTHROPIC_API_KEY"] == ""
    assert not any(is_title_call(body) for body in fake_openai.side_requests)
    with closing(connect()) as database:
        kept = database.execute(
            "SELECT model, input_tokens, cache_write_tokens, output_tokens, cost_usd FROM usage"
            " WHERE task = 'title'"
        ).fetchall()
    assert kept == [("claude-opus-5-5", 400, 600, 12, 0.0)], "the user's plan pays for it"
    assert events[-1]["payload"]["status"] == "complete"


def test_a_call_that_asks_for_json_gets_claudes_json(fake_claude: FakeClaude) -> None:
    fake_claude.answer('{"verdict": "yes"}')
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
    [call] = fake_claude.calls
    assert call.options.output_format == {"type": "json_schema", "schema": schema}
    assert call.prompt == "Acme raised its prices."
    assert call.instructions == "Say whether the message is about pricing."


def test_claude_failing_a_call_fails_it_as_a_model_error(fake_claude: FakeClaude) -> None:
    fake_claude.answer(None)
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with pytest.raises(ModelError) as failed:
        _reply(request)

    assert not isinstance(failed.value, ModelNotSetUp) and not failed.value.retryable


def test_a_call_on_claude_signed_out_is_the_users_to_fix_and_names_the_subscription(
    fake_claude: FakeClaude,
) -> None:
    fake_claude.signed_in = False
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with pytest.raises(ModelNotSetUp) as failed:
        _reply(request)

    assert failed.value.failure == "your_key"
    assert str(failed.value).startswith("Atlas can't use your Claude subscription: ")
    assert str(failed.value).endswith("or choose another in Settings › Language.")


def test_a_look_at_a_picture_runs_on_claude_with_the_image_block(fake_claude: FakeClaude) -> None:
    fake_claude.answer("A green Play button at (797, 175).")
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

    assert reply.text == "A green Play button at (797, 175)."
    assert len(fake_claude.calls) == 1
    assert fake_claude.calls[0].messages == [
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": [
                    {"type": "text", "text": "What is this?"},
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": "iVBORw0KGgo=",
                        },
                    },
                ],
            },
            "parent_tool_use_id": None,
        }
    ]
    assert NEEDS_A_KEY.endswith("Settings › Language.")


def test_choosing_the_plan_in_settings_sends_the_next_review_to_claude_with_no_restart(
    fake_claude: FakeClaude,
) -> None:
    config.save_line("model", "null")
    verdict = blocked(REASON, "Let Atlas set up its own work").arguments
    assert isinstance(verdict, dict)
    fake_claude.answer(json.dumps(verdict), when=reviewing)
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
        model_keys.choose_subscription(database, "claude", now=time.time())
        after = asyncio.run(auto_review.check(reviewer, action, excerpt, rules))

    assert isinstance(before, ReviewFailed), "with no key and no plan a review fails to a card"
    assert isinstance(after, Verdict) and after.decision == "BLOCK"
    assert after.reason == REASON
    assert len([call for call in fake_claude.calls if reviewing(call)]) == 1


def test_an_action_auto_review_blocks_on_claude_becomes_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    verdict = blocked(REASON, "Let Atlas set up its own work").arguments
    assert isinstance(verdict, dict)
    fake_claude.answer(json.dumps(verdict), when=reviewing)
    fake_claude.answer(json.dumps(verdict), when=reviewing)
    retry = {**ROUTINE, "request_approval": True, "block_reason": REASON}
    fake_claude.turn(
        Step(Use("mcp__atlas__UpdateRoutine", ROUTINE, "toolu_first")),
        Step(Use("mcp__atlas__UpdateRoutine", retry, "toolu_retry")),
        Step(_said("It waits for your Allow.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    reviews = [call for call in fake_claude.calls if reviewing(call)]
    assert len(reviews) == 2
    review = reviews[0]
    assert review.options.output_format is not None
    assert "blocked_effect" in json.dumps(review.options.output_format["schema"])
    assert "UpdateRoutine" in review.prompt
    assert not any(is_auto_review_call(body) for body in fake_openai.side_requests)
    assert rpc.call("routine.list")["routines"] == []


def test_a_review_claude_cant_answer_refuses_without_a_card(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.answer(None, when=reviewing)
    fake_claude.turn(
        Step(Use("mcp__atlas__UpdateRoutine", ROUTINE, "toolu_first")),
        Step(_said("The review failed, so nothing was saved.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    assert [e for e in events if e["type"] == "approval.request"] == []
    assert len([call for call in fake_claude.calls if reviewing(call)]) == 1
    assert rpc.call("routine.list")["routines"] == []


def test_a_call_on_the_account_for_atlas_alone_signed_out_says_sign_in_again_from_settings(
    fake_claude: FakeClaude,
) -> None:
    fake_claude.signed_in = False
    paths.plan_sign_in_dir("claude").mkdir(parents=True, mode=0o700)
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", sign_in="atlas", now=time.time())
        transport = OpenAITransport(
            None, model=config.language_model().model, profile="dana", database=database
        )
        with pytest.raises(ModelNotSetUp) as failed:
            asyncio.run(transport.reply(request))

    assert str(failed.value) == claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]


def test_a_call_on_the_account_for_atlas_alone_whose_folder_is_gone_starts_no_claude_code(
    fake_claude: FakeClaude,
) -> None:
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", sign_in="atlas", now=time.time())
        transport = OpenAITransport(
            None, model=config.language_model().model, profile="dana", database=database
        )
        with pytest.raises(ModelNotSetUp) as failed:
            asyncio.run(transport.reply(request))

    assert str(failed.value) == claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]
    assert fake_claude.calls == []
    assert not paths.plan_sign_in_dir("claude").exists()


def test_a_call_on_the_account_for_atlas_alone_with_its_program_gone_says_sign_in_in_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.plan_sign_in_dir("claude").mkdir(parents=True, mode=0o700)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(claude_subscription, "INSTALL_PLACES", ())
    request = ModelRequest(
        "Name this chat.", [Message("user", "Hi")], "none", 20, cache_scope="title", runs_own=False
    )

    with closing(connect()) as database:
        model_keys.choose_subscription(database, "claude", sign_in="atlas", now=time.time())
        transport = OpenAITransport(
            None, model=config.language_model().model, profile="dana", database=database
        )
        with pytest.raises(ModelNotSetUp) as failed:
            asyncio.run(transport.reply(request))

    assert str(failed.value) == claude_subscription.SIGN_IN_WORDS["atlas-not-installed"]


@pytest.mark.parametrize(
    ("asked", "expected"),
    [("none", "low"), ("low", "low"), ("medium", "medium"), ("high", "high"), ("max", "max")],
)
def test_side_calls_on_claude_pass_mapped_effort(
    fake_claude: FakeClaude, asked: config.Effort, expected: str
) -> None:
    fake_claude.answer("Ok.")
    request = ModelRequest(
        "Check this.",
        [Message("user", "Hi")],
        asked,
        100,
        cache_scope="auto_review",
        runs_own=False,
    )

    _reply(request)

    [call] = fake_claude.calls
    assert call.options.effort == expected
