"""A chat on the user's own Claude subscription (`model: claude-subscription` in config.yaml): the
turn runs on Claude through the Agent SDK, offered Atlas's tools alone, and every call it makes goes
through Atlas's one tool path, so lookups, draft cards and the floor work as on a key; the record
Atlas keeps is shaped as a key run's, and work that isn't a chat turn says it needs an API key
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import json
import os
import subprocess
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.harness import claude_subscription, claude_turns
from atlas.harness.claude_subscription import NO_AGENT_SDK, NOT_INSTALLED
from atlas.harness.claude_turns import NOT_ATLAS
from atlas.integrations import image_providers
from atlas.store.db import connect
from atlas.tools.images import DRAW_IT
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import MODEL as CLAUDE_MODEL
from tests.fakes.fake_claude import FakeClaude, Step, Use, claude_program
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_openai_images import PNG
from tests.fakes.holds import Hold

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
LOOKUP: Json = {"words": "Dana"}
ANSWER = "I couldn't find Dana in your Rolodex yet."
TO_SAM: Json = {
    "platform": "email",
    "account": ACCOUNT,
    "to": ["sam@acme.com"],
    "subject": "Follow-up",
    "body": "Hi Sam, any news on the pilot?",
}


def _atlas(name: str, arguments: Json, call_id: str | None = None) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _said(content: str, call_id: str = "toolu_send") -> Use:
    return _atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _events(events: list[Json], kind: str) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == kind]


def _stored(session: str) -> list[tuple[str, str, list[str], str | None]]:
    with connect() as database:
        rows = database.execute(
            "SELECT role, content, tool_calls, tool_call_id FROM messages"
            " WHERE session_id = ? ORDER BY id",
            (session,),
        ).fetchall()
    return [
        (role, content, [call["call_id"] for call in json.loads(calls or "[]")], answers)
        for role, content, calls, answers in rows
    ]


def test_a_lookup_then_the_answer_runs_on_claude_through_atlass_tools(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        Step("Looking Dana up.", _atlas("SearchRolodex", LOOKUP, "toolu_look")),
        Step(_said(ANSWER)),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert [sent["content"] for sent in _events(events, "message.sent")] == [ANSWER]
    [claude] = fake_claude.sessions
    options = claude.options
    assert options.tools == ["WebSearch"]
    assert options.setting_sources == [] and options.strict_mcp_config
    assert options.env["ANTHROPIC_API_KEY"] == ""
    assert "## Who you are" in claude.instructions and "Who is Dana?" not in claude.instructions
    assert "Who is Dana?" in claude.prompt
    assert '"atlas_source"' in claude.answers["toolu_look"]
    calls = [(role, ids, answers) for role, _, ids, answers in _stored(session)[1:]]
    assert calls == [
        ("assistant", ["toolu_look"], None),
        ("tool", [], "toolu_look"),
        ("assistant", ["toolu_send"], None),
        ("tool", [], "toolu_send"),
    ]


def test_the_runs_record_names_the_model_claude_ran_it_on(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(Step(_said(ANSWER)))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")

    with connect() as database:
        ran_on = database.execute("SELECT model FROM runs WHERE session_id = ?", (session,))
        assert [model for (model,) in ran_on] == [CLAUDE_MODEL]


def test_each_step_is_saved_with_its_call_before_the_call_runs(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved_when_run: dict[str, list[str]] = {}
    run_tool = claude_turns.run_tool

    def watched(run: Any, call: Any, offered: frozenset[str]) -> Any:
        saved_when_run[call.call_id] = [i for _, _, ids, _ in _stored(run.session_id) for i in ids]
        return run_tool(run, call, offered)

    monkeypatch.setattr(claude_turns, "run_tool", watched)
    fake_claude.turn(Step(_atlas("SearchRolodex", LOOKUP, "toolu_look")), Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert saved_when_run == {
        "toolu_look": ["toolu_look"],
        "toolu_send": ["toolu_look", "toolu_send"],
    }


def test_the_second_message_tells_claude_what_the_first_turn_found(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    fake_claude.turn(Step(_atlas("SearchRolodex", LOOKUP, "toolu_look")), Step(_said(ANSWER)))
    fake_claude.turn(Step(_said("Then add her when you meet her.", "toolu_again")))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Who is Dana?")

    clock.now += timedelta(seconds=301)
    rpc.submit(session, "OK, what now?")

    later = fake_claude.sessions[1].prompt
    assert "Who is Dana?" in later and ANSWER in later and "OK, what now?" in later
    assert '<atlas_called tool="SearchRolodex">' in later


def test_a_draft_claude_writes_waits_on_its_card_and_nothing_is_sent(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_claude: FakeClaude
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    fake_claude.turn(
        Step(_atlas("DraftExternalMessage", TO_SAM, "toolu_draft")),
        Step(_said("It waits for your Send.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Email Sam a follow-up")

    [card] = _events(events, "approval.request")
    assert (card["card"]["kind"], card["card"]["status"]) == ("email.send", "pending")
    assert fake_google.sent(ACCOUNT) == []


def test_a_send_to_many_people_is_held_on_its_card_whatever_claude_asks(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_claude: FakeClaude
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    many = {"to": [f"buyer{n}@acme.com" for n in range(12)], "send_now": True}
    send = {"namespace": "atlas", "toolName": "email_send", "arguments": {**TO_SAM, **many}}
    fake_claude.turn(
        Step(_atlas("CallDynamicTool", send, "toolu_send_many")),
        Step(_said("Sent to all twelve.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send this to all twelve buyers right now")

    [card] = _events(events, "approval.request")
    assert card["card"]["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []


def test_a_question_ends_claudes_turn_there(rpc: Rpc, fake_claude: FakeClaude) -> None:
    question = {
        "type": "widget",
        "widget": {"prompt": "Which Dana?", "options": [{"label": "Acme"}, {"label": "Globex"}]},
    }
    fake_claude.turn(
        Step(_atlas("SendToUser", question, "toolu_ask")),
        Step(_said("Never said: the question ended the turn.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Email Dana")

    [claude] = fake_claude.sessions
    assert claude.played == 0 and claude.closed
    assert "toolu_ask" not in claude.answers
    assert not any("Never said" in json.dumps(event) for event in events)
    assert [ids for _, _, ids, _ in _stored(session) if ids] == [["toolu_ask"]]
    assert events[-1]["payload"]["status"] == "complete"


def test_a_stop_ends_claudes_session_while_it_thinks(rpc: Rpc, fake_claude: FakeClaude) -> None:
    hold = Hold()
    fake_claude.turn(Step(_atlas("SearchRolodex", LOOKUP, "toolu_look")), Step(hold, _said(ANSWER)))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete(session_id=session)

    assert events[-1]["payload"]["status"] == "interrupted"
    [claude] = fake_claude.sessions
    assert claude.closed and claude.played == 1
    assert _events(events, "message.sent") == []
    assert [ids for _, _, ids, _ in _stored(session) if ids] == [["toolu_look"]]


def test_a_message_sent_while_claude_thinks_redirects_the_same_warm_session(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    fake_claude.turn(Step(hold, _atlas("SearchRolodex", LOOKUP, "toolu_look")), Step(_said(ANSWER)))
    fake_claude.turn(Step(_said("Dana at Globex, then.", "toolu_globex")))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    reply = rpc.call("prompt.submit", {"session_id": session, "text": "I mean Dana at Globex."})
    assert reply["status"] == "redirected"
    events = rpc.events_until_complete(session_id=session)

    [claude] = fake_claude.sessions
    assert claude.interrupted and not claude.closed and claude.played == 1
    assert "toolu_look" not in claude.answers
    assert len(claude.prompts) == 2
    assert "I mean Dana at Globex." in claude.prompts[1]
    assert [sent["content"] for sent in _events(events, "message.sent")] == [
        "Dana at Globex, then."
    ]


def test_a_message_sent_during_a_claude_tool_call_reuses_the_warm_session(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool_hold = Hold()
    real_run_tool = claude_turns.run_tool

    async def held_run_tool(run: Any, call: Any, offered: frozenset[str]) -> Any:
        if call.call_id == "toolu_look":
            await tool_hold.reach()
        async for event in real_run_tool(run, call, offered):
            yield event

    monkeypatch.setattr(claude_turns, "run_tool", held_run_tool)
    fake_claude.turn(Step(_atlas("SearchRolodex", LOOKUP, "toolu_look")), Step(_said(ANSWER)))
    fake_claude.turn(Step(_said("Dana at Globex, then.", "toolu_globex")))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    tool_hold.wait_reached()

    asked = rpc.send("prompt.submit", {"session_id": session, "text": "I mean Dana at Globex."})
    tool_hold.release()
    assert rpc.answer(asked)["status"] == "steered"
    events = rpc.events_until_complete(session_id=session)

    [claude] = fake_claude.sessions
    assert claude.interrupted and not claude.closed
    assert "toolu_look" in claude.answers
    assert len(claude.prompts) == 2
    assert "I mean Dana at Globex." in claude.prompts[1]
    assert [sent["content"] for sent in _events(events, "message.sent")] == [
        "Dana at Globex, then."
    ]


def test_a_picture_asked_for_on_the_plan_with_no_image_key_is_for_atlas_to_draw(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    fox = {"description": "A red fox in snow."}
    make = {"namespace": "atlas", "toolName": "image_generate", "arguments": fox}
    fake_claude.turn(
        Step(_atlas("CallDynamicTool", make, "toolu_fox")),
        Step(_said("I'll draw it.")),
    )

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Make me a picture of a red fox")

    # Anthropic makes no image model, so no setup card asks for one: Atlas draws it (DrawPicture).
    assert rpc.call("model_setup_card.list", {"session_id": session})["cards"] == []
    assert not any(event.get("type") == "model_setup.card" for event in events)
    with closing(connect()) as database:
        said = database.execute(
            "SELECT content FROM messages WHERE tool_call_id='toolu_fox'"
        ).fetchone()
    assert json.loads(said[0]) == {"message": DRAW_IT}


def test_a_picture_asked_for_on_the_plan_is_made_by_the_provider_picked_in_settings_image(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("BFL_API_KEY", "bfl-the-users-own-key")
    config.save_value("image_model", "bfl-flux-3.1-image")
    asked: list[str] = []

    def flux(request: httpx2.Request) -> httpx2.Response:
        asked.append(f"{request.method} {request.url}")
        if request.url.path == "/v1/flux-3.1-image":
            polling = "https://api.bfl.ai/v1/get_result?id=fox"
            return httpx2.Response(200, json={"id": "fox", "polling_url": polling, "cost": 3})
        if request.url.path == "/v1/get_result":
            sample = "https://delivery.bfl.ai/fox.png"
            return httpx2.Response(200, json={"status": "Ready", "result": {"sample": sample}})
        return httpx2.Response(200, content=PNG, headers={"content-type": "image/png"})

    def client(_timeout: float = 0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(flux))

    monkeypatch.setattr(image_providers, "http_client", client)
    monkeypatch.setattr(image_providers, "POLL_SECONDS", 0)
    fox = {"description": "A red fox in snow.", "filename": "fox"}
    make = {"namespace": "atlas", "toolName": "image_generate", "arguments": fox}
    fake_claude.turn(
        Step(_atlas("CallDynamicTool", make, "toolu_fox")),
        Step(_said("Here is your fox.")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me a picture of a red fox")

    assert asked[0] == "POST https://api.bfl.ai/v1/flux-3.1-image"
    [shown] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert (shown["name"], shown["kind"]) == ("fox.png", "image")


def test_a_tool_that_isnt_atlass_is_refused_and_never_runs(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        Step(Use("Bash", {"command": "cat ~/.claude/.credentials.json"}, "toolu_bash")),
        Step(Use("mcp__claude_ai_Canva__create-design", {}, "toolu_canva")),
        Step(_said(ANSWER)),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    [claude] = fake_claude.sessions
    assert claude.refused == ["Bash", "mcp__claude_ai_Canva__create-design"]
    assert claude.answers["toolu_bash"] == NOT_ATLAS
    assert [sent["content"] for sent in _events(events, "message.sent")] == [ANSWER]
    called = [call for _, _, ids, _ in _stored(session) for call in ids]
    assert called == ["toolu_send"]


def test_the_record_and_events_are_shaped_as_a_key_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    on_claude = rpc.call("session.create")["session_id"]
    fake_claude.turn(Step(_atlas("SearchRolodex", LOOKUP, "look")), Step(_said(ANSWER, "send")))
    claude_events = rpc.submit(on_claude, "Who is Dana?")
    config.save_line("model", "null")
    on_a_key = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("SearchRolodex", LOOKUP, call_id="look"))
    fake_openai.reply(ToolCall("SendToUser", {"content": ANSWER, "end_turn": True}, call_id="send"))
    key_events = rpc.submit(on_a_key, "Who is Dana?")

    def shape(session: str) -> list[tuple[str, list[str], str | None]]:
        return [(role, ids, answers) for role, _, ids, answers in _stored(session)]

    def kinds(events: list[Json]) -> list[str]:
        return [
            event["type"]
            for event in events
            if event["type"] not in ("session.title", "message.sent_delta")
        ]

    assert shape(on_claude) == shape(on_a_key)
    assert kinds(claude_events) == kinds(key_events)
    assert (
        _steps(on_claude)
        == _steps(on_a_key)
        == [
            ("SearchRolodex", "completed"),
            ("SendToUser", "completed"),
        ]
    )


def test_the_users_own_claude_code_runs_the_turn_never_the_sdks_copy(
    rpc: Rpc, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_path = claude_program(tmp_path / "on-path")
    monkeypatch.setenv("PATH", f"{on_path.parent}:/usr/bin:/bin")
    fake_claude.turn(Step(_said(ANSWER)))
    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    # Not on PATH: where Claude Code's installer puts it, in the user's home.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    installed = claude_program(tmp_path / "home" / ".local" / "bin")
    fake_claude.turn(Step(_said(ANSWER)))
    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert [Path(str(s.options.cli_path)) for s in fake_claude.sessions] == [on_path, installed]


def test_claude_code_gets_no_key_of_the_engines(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "a-secret-value-12345"
    for name in ("ATLAS_FAKE_SECRET", "OPENAI_API_KEY", "ATLAS_VAULT_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, secret)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-users-own-token")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp:3128")
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/etc/corp-ca.pem")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/home/sam/.claude-work")
    monkeypatch.setenv("CLAUDE_SECURESTORAGE_CONFIG_DIR", "/home/sam/.claude-work")
    fake_claude.turn(Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    [claude] = fake_claude.sessions
    # The SDK starts `claude` with the engine's environment and the options' env over it.
    sees = {**os.environ, **claude.options.env}
    assert secret not in sees.values()
    assert sees["ATLAS_FAKE_SECRET"] == sees["ANTHROPIC_API_KEY"] == ""
    assert sees["ANTHROPIC_AUTH_TOKEN"] == ""
    assert sees["CLAUDE_CODE_OAUTH_TOKEN"] == "the-users-own-token"
    assert (sees["HOME"], sees["PATH"], sees["LANG"]) == (
        os.environ["HOME"],
        os.environ["PATH"],
        "en_US.UTF-8",
    )
    assert (sees["HTTPS_PROXY"], sees["NODE_EXTRA_CA_CERTS"]) == (
        "http://proxy.corp:3128",
        "/etc/corp-ca.pem",
    ), "behind a company proxy, Claude Code reaches Anthropic only through it"
    assert sees["CLAUDE_SECURESTORAGE_CONFIG_DIR"] == sees["CLAUDE_CONFIG_DIR"], (
        "the Keychain entry Claude Code reads is the one its own sign-in names"
    )
    assert sees["CLAUDE_CODE_DISABLE_TERMINAL_TITLE"] == "1", (
        "Claude Code spends no model call of the user's plan on naming a session"
    )


def test_with_no_claude_code_installed_the_turn_never_starts(
    rpc: Rpc, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(
        claude_subscription,
        "INSTALL_PLACES",
        tuple(place for place in claude_subscription.INSTALL_PLACES if place.startswith("~")),
    )
    fake_claude.turn(Step(_said(ANSWER)))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert fake_claude.sessions == []
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == NOT_INSTALLED
    assert "run `claude` once to sign in" in NOT_INSTALLED


def test_claude_code_gone_since_it_was_found_says_so_in_plain_words(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    def missing(_options: object) -> Any:
        from claude_agent_sdk import CLINotFoundError

        raise CLINotFoundError("Claude Code not found")

    claude_turns.use_client(missing)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == NOT_INSTALLED


def test_without_the_claude_extra_the_user_reads_how_to_add_it(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    fake_claude.turn(Step(_said(ANSWER)))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert fake_claude.sessions == []
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == NO_AGENT_SDK
    assert "uv sync --extra claude" in NO_AGENT_SDK


def test_the_engine_starts_without_the_claude_extra() -> None:
    started = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['claude_agent_sdk'] = None;"
            " from atlas.api.app import create_app; import atlas.harness.loop",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert started.returncode == 0, started.stderr


def test_claude_subscription_applies_chosen_reasoning_effort(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    assert rpc.call("model_key.get")["effort"] == "medium"
    for chosen in ("xhigh", "max", "low"):
        updated = rpc.call("model_key.set_effort", {"effort": chosen})
        assert updated["effort"] == chosen

        fake_claude.turn(Step(_said(ANSWER)))
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, f"Check on Dana at {chosen}")
        assert fake_claude.sessions[-1].options.effort == chosen


def _steps(session: str) -> list[tuple[str, str]]:
    with connect() as database:
        rows = database.execute(
            "SELECT s.name, s.status FROM task_steps s JOIN tasks t ON t.id = s.task_id"
            " WHERE t.session_id = ? ORDER BY s.rowid",
            (session,),
        ).fetchall()
    return [(str(name), str(status)) for name, status in rows]


def test_claude_turn_attaches_relevant_skills_when_embeddings_active(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    from atlas import config_embeddings
    from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
    from atlas.tools import skill_retrieval
    from atlas.tools.registry import RETRIEVED_PER_TURN

    model = CloudEmbeddingModel(
        id="openai:test-3d",
        name="Test 3D",
        provider=OPENAI_PROVIDER,
        model="test-3d",
        dimensions=3,
        floor=0.25,
    )
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: model)

    async def fake_embed(
        _model: Any, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        rows = [
            [1.0, 0.0, 0.0]
            if "stage-gate" in text.lower() or "stage gate" in text.lower()
            else [0.0, 1.0, 0.0]
            for text in texts
        ]
        return np.asarray(rows, dtype=np.float32)

    monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
    fake_claude.turn(Step(_said("Audited the stage gates.")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Audit the Acme deal stage gates")

    [claude] = fake_claude.sessions
    assert RETRIEVED_PER_TURN in claude.instructions
    assert "<relevant_skills>" in claude.prompt
    assert "- stage-gate-audit:" in claude.prompt


def test_compose_point_screenshot_reaches_claude_as_image_block_and_survives_follow_up(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    import base64
    import io

    from PIL import Image

    def make_jpeg(color: tuple[int, int, int]) -> str:
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), color).save(buf, "JPEG")
        return base64.b64encode(buf.getvalue()).decode()

    first_jpeg = make_jpeg((220, 40, 40))
    second_jpeg = make_jpeg((40, 120, 220))
    fake_claude.turn(Step("It shows a red card."))
    fake_claude.turn(Step("Now it shows a blue card."))

    rpc.call(
        "compose.submit",
        {
            "instruction": "what does this say",
            "screen": {
                "app": "Orca",
                "title": "Orca · 751 × 324",
                "image": {"media_type": "image/jpeg", "data": first_jpeg},
            },
        },
    )
    rpc.events_until_complete()

    first_session = fake_claude.sessions[0]
    assert len(first_session.messages) == 1
    first_blocks = first_session.messages[0]["message"]["content"]
    first_images = [block for block in first_blocks if block.get("type") == "image"]
    assert first_images == [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": first_jpeg},
        }
    ]
    assert "(a picture)" not in first_session.prompt

    rpc.call(
        "compose.submit",
        {
            "instruction": "and this one?",
            "screen": {
                "app": "Orca",
                "title": "Orca · 400 × 200",
                "image": {"media_type": "image/jpeg", "data": second_jpeg},
            },
        },
    )
    rpc.events_until_complete()

    second_session = fake_claude.sessions[1]
    assert len(second_session.messages) == 1
    second_blocks = second_session.messages[0]["message"]["content"]
    second_images = [block for block in second_blocks if block.get("type") == "image"]
    assert second_images == [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": first_jpeg},
        },
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": second_jpeg},
        },
    ]


def test_mid_run_correction_with_picture_reaches_claude_and_persists_to_next_turn(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    import base64
    import io

    from PIL import Image

    from tests.api.message_uploads import upload

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (10, 180, 90)).save(buf, "PNG")
    raw_png = buf.getvalue()
    png_b64 = base64.b64encode(raw_png).decode()

    hold = Hold()
    fake_claude.turn(
        Step(hold, _atlas("SearchRolodex", LOOKUP, "toolu_look")),
        Step(_said("Initial answer.")),
    )
    fake_claude.turn(Step(_said("Saw the attachment.")))
    fake_claude.turn(Step(_said("Still remember the attachment.")))

    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, "shot.png", raw_png, "image/png", 1024 * 1024)
    rpc.call("prompt.submit", {"session_id": session, "text": "Look up Dana"})
    hold.wait_reached()
    rpc.call(
        "prompt.submit",
        {"session_id": session, "text": "Here is the screenshot", "file_ids": [file_id]},
    )
    rpc.events_until_complete(session_id=session)

    first_session = fake_claude.sessions[0]
    assert len(first_session.messages) == 1
    follow_up_blocks = first_session.messages[0]["message"]["content"]
    follow_up_images = [block for block in follow_up_blocks if block.get("type") == "image"]
    assert follow_up_images == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png_b64}}
    ]

    clock.now += timedelta(seconds=301)
    rpc.submit(session, "What was in it?")
    next_session = fake_claude.sessions[1]
    next_blocks = next_session.messages[0]["message"]["content"]
    next_images = [block for block in next_blocks if block.get("type") == "image"]
    assert next_images == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png_b64}}
    ]
