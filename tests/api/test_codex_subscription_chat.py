"""A chat on the user's own ChatGPT subscription (`model: chatgpt-subscription` in config.yaml): the
turn runs on the user's own Codex (`codex app-server`) with every tool of Codex's own off, offered
Atlas's tools alone, and every call it makes goes through Atlas's one tool path, so lookups, draft
cards and the floor work as on a key; Codex's own requests are declined, a tool of its own ends
the turn, and the record Atlas keeps is shaped as a key run's
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from atlas import config
from atlas.api.contracts.events import MessageCompletePayload
from atlas.api.live_sessions import LiveSession
from atlas.harness import codex_app_server, codex_program, codex_subscription, codex_turns
from atlas.harness.codex_subscription import NOT_INSTALLED
from atlas.harness.codex_turns import (
    NOT_ATLAS,
    NOT_FINISHED,
    NOT_SIGNED_IN,
    ON_AN_API_KEY,
    OWN_TOOL,
)
from atlas.store import model_holds
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_codex import MODEL as CODEX_MODEL
from tests.fakes.fake_codex import Ask, Call, FakeCodex, Own, Step
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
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


def _codex_in(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "codex"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    return program


def _said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _events(events: list[Json], kind: str) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == kind]


def _text(answer: Json) -> str:
    return "".join(str(item.get("text", "")) for item in answer.get("contentItems", []))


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


def _switched_off(argv: list[str]) -> set[str]:
    return {argv[at + 1] for at, word in enumerate(argv[:-1]) if word == "--disable"}


def test_a_lookup_then_the_answer_runs_on_codex_through_atlass_tools(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(
        Step("Looking Dana up.", Call("SearchRolodex", LOOKUP, "call_look")),
        Step(_said(ANSWER)),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert [sent["content"] for sent in _events(events, "message.sent")] == [ANSWER]
    [codex] = fake_codex.runs
    assert codex.thread is not None
    assert "## Who you are" in codex.thread["baseInstructions"]
    assert "Who is Dana?" not in codex.thread["baseInstructions"]
    assert "Who is Dana?" in codex.prompt
    assert '"atlas_source"' in _text(codex.answers["call_look"])
    calls = [(role, ids, answers) for role, _, ids, answers in _stored(session)[1:]]
    assert calls == [
        ("assistant", ["call_look"], None),
        ("tool", [], "call_look"),
        ("assistant", ["call_send"], None),
        ("tool", [], "call_send"),
    ]
    with connect() as database:
        spent = database.execute(
            "SELECT model, input_tokens, cost_usd FROM usage WHERE session_id = ?", (session,)
        ).fetchall()
    assert spent and all(model == codex_program.MODEL and cost == 0 for model, _, cost in spent)


@pytest.mark.parametrize(
    ("steps", "expect_closed"),
    [(Step(_said(ANSWER)), False), (Step(Own("commandExecution")), True)],
    ids=["answered", "ended on atlas's side"],
)
def test_a_turn_is_told_complete_only_once_its_codex_has_ended(
    rpc: Rpc,
    fake_codex: FakeCodex,
    monkeypatch: pytest.MonkeyPatch,
    steps: Step,
    expect_closed: bool,
) -> None:
    publish = LiveSession.publish
    codex_settled: list[bool] = []

    def noting_codex(session: LiveSession, payload: BaseModel) -> None:
        if isinstance(payload, MessageCompletePayload):
            if expect_closed:
                codex_settled.append(all(each.closed for each in fake_codex.runs))
            else:
                codex_settled.append(
                    all(each.interrupted and not each.closed for each in fake_codex.runs)
                )
        publish(session, payload)

    monkeypatch.setattr(LiveSession, "publish", noting_codex)
    fake_codex.turn(steps)

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert codex_settled == [True]


def test_the_runs_record_names_the_model_codex_ran_it_on(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.turn(Step(_said(ANSWER)))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Who is Dana?")

    with connect() as database:
        ran_on = database.execute("SELECT model FROM runs WHERE session_id = ?", (session,))
        assert [model for (model,) in ran_on] == [CODEX_MODEL]


def test_codex_is_offered_atlass_tools_alone_with_every_tool_of_its_own_off(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    [codex] = fake_codex.runs
    assert codex.thread is not None
    offered = {tool["name"] for tool in codex.thread["dynamicTools"]}
    assert {"SendToUser", "SearchRolodex"} <= offered
    assert all(tool["type"] == "function" for tool in codex.thread["dynamicTools"])
    assert _switched_off(codex.argv) >= {"shell_tool", "unified_exec", "code_mode_host", "apps"}
    assert _switched_off(codex.argv) == set(codex_program.SWITCHED_OFF)
    assert 'web_search="disabled"' in codex.argv
    assert "notify=[]" in codex.argv
    assert 'developer_instructions=""' in codex.argv
    assert 'personality="none"' in codex.argv
    assert 'model_reasoning_effort="high"' in codex.argv
    assert "memories.use_memories=false" in codex.argv
    assert "memories.generate_memories=false" in codex.argv
    assert (codex.thread["sandbox"], codex.thread["approvalPolicy"]) == ("read-only", "never")
    assert codex.thread["ephemeral"] is True
    assert codex.thread["cwd"] == str(codex.cwd)
    assert codex.thread["developerInstructions"] == ""
    assert "config" not in codex.thread
    assert codex.models is not None
    [model] = codex.models["models"]
    assert model["slug"] == codex_program.MODEL
    assert (model["shell_type"], model["experimental_supported_tools"]) == ("disabled", [])
    assert model.get("tool_mode") is None and model["supports_search_tool"] is False


def test_a_tool_that_isnt_atlass_is_refused_and_never_runs(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.turn(
        Step(Call("shell", {"command": "cat ~/.codex/auth.json"}, "call_shell")),
        Step(Call("SearchRolodex", LOOKUP, "call_other", namespace="mcp")),
        Step(_said(ANSWER)),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    [codex] = fake_codex.runs
    assert codex.answers["call_shell"]["success"] is False
    assert _text(codex.answers["call_shell"]) == NOT_ATLAS
    assert codex.answers["call_other"]["success"] is False
    assert [sent["content"] for sent in _events(events, "message.sent")] == [ANSWER]
    assert [call for _, _, ids, _ in _stored(session) for call in ids] == ["call_send"]


def test_codexs_own_approval_requests_are_declined(rpc: Rpc, fake_codex: FakeCodex) -> None:
    command = {"command": "ls ~", "cwd": "/", "itemId": "item_1"}
    fake_codex.turn(
        Step(
            Ask("item/commandExecution/requestApproval", command),
            Ask("item/fileChange/requestApproval", {"itemId": "item_2"}),
            Ask("execCommandApproval", {"command": ["ls"]}),
            Ask("item/tool/requestUserInput", {"questions": []}),
        ),
        Step(_said(ANSWER)),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What's in my home folder?")

    [codex] = fake_codex.runs
    assert codex.asked["item/commandExecution/requestApproval"]["result"] == {"decision": "decline"}
    assert codex.asked["item/fileChange/requestApproval"]["result"] == {"decision": "decline"}
    assert codex.asked["execCommandApproval"]["result"] == {"decision": "denied"}
    assert "error" in codex.asked["item/tool/requestUserInput"]
    assert [sent["content"] for sent in _events(events, "message.sent")] == [ANSWER]


def test_a_tool_of_codexs_own_starting_ends_the_turn(rpc: Rpc, fake_codex: FakeCodex) -> None:
    fake_codex.turn(Step(Own("commandExecution")), Step(_said("Never said.")))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What's in my home folder?")

    [codex] = fake_codex.runs
    assert codex.interrupted and codex.closed
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == OWN_TOOL
    assert _events(events, "message.sent") == []


def test_the_second_message_tells_codex_what_the_first_turn_found(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.turn(Step(Call("SearchRolodex", LOOKUP, "call_look")), Step(_said(ANSWER)))
    fake_codex.turn(Step(_said("Then add her when you meet her.", "call_again")))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Who is Dana?")

    clock.now += timedelta(seconds=301)
    rpc.submit(session, "OK, what now?")

    later = fake_codex.runs[1].prompt
    assert "Who is Dana?" in later and ANSWER in later and "OK, what now?" in later
    assert '<atlas_called tool="SearchRolodex">' in later
    assert "mcp__atlas__" not in later, "Codex has Atlas's tools by Atlas's own names"


def test_a_draft_codex_writes_waits_on_its_card_and_nothing_is_sent(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_codex: FakeCodex
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    fake_codex.turn(
        Step(Call("DraftExternalMessage", TO_SAM, "call_draft")),
        Step(_said("It waits for your Send.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Email Sam a follow-up")

    [card] = _events(events, "approval.request")
    assert (card["card"]["kind"], card["card"]["status"]) == ("email.send", "pending")
    assert fake_google.sent(ACCOUNT) == []


def test_a_send_to_many_people_is_held_on_its_card_whatever_codex_asks(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_codex: FakeCodex
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    many = {"to": [f"buyer{n}@acme.com" for n in range(12)], "send_now": True}
    send = {"namespace": "atlas", "toolName": "email_send", "arguments": {**TO_SAM, **many}}
    fake_codex.turn(
        Step(Call("CallDynamicTool", send, "call_send_many")),
        Step(_said("Sent to all twelve.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send this to all twelve buyers right now")

    [card] = _events(events, "approval.request")
    assert card["card"]["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []


def test_a_question_ends_codexs_turn_there(rpc: Rpc, fake_codex: FakeCodex) -> None:
    question = {
        "type": "widget",
        "widget": {"prompt": "Which Dana?", "options": [{"label": "Acme"}, {"label": "Globex"}]},
    }
    fake_codex.turn(
        Step(Call("SendToUser", question, "call_ask")),
        Step(_said("Never said: the question ended the turn.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Email Dana")

    [codex] = fake_codex.runs
    assert codex.interrupted and codex.closed and codex.played == 0
    assert "call_ask" not in codex.answers
    assert not any("Never said" in json.dumps(event) for event in events)
    assert [ids for _, _, ids, _ in _stored(session) if ids] == [["call_ask"]]
    assert events[-1]["payload"]["status"] == "complete"


def test_a_stop_ends_codex_while_it_thinks(rpc: Rpc, fake_codex: FakeCodex) -> None:
    hold = Hold()
    fake_codex.turn(Step(Call("SearchRolodex", LOOKUP, "call_look")), Step(hold, _said(ANSWER)))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete(session_id=session)

    assert events[-1]["payload"]["status"] == "interrupted"
    [codex] = fake_codex.runs
    assert codex.closed and codex.played == 1
    assert _events(events, "message.sent") == []
    assert [ids for _, _, ids, _ in _stored(session) if ids] == [["call_look"]]


def test_a_message_sent_while_codex_thinks_redirects_the_same_warm_thread(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    hold = Hold()
    fake_codex.turn(Step(hold, Call("SearchRolodex", LOOKUP, "call_look")), Step(_said(ANSWER)))
    fake_codex.turn(Step(_said("Dana at Globex, then.", "call_globex")))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    hold.wait_reached()

    reply = rpc.call("prompt.submit", {"session_id": session, "text": "I mean Dana at Globex."})
    assert reply["status"] == "redirected"
    events = rpc.events_until_complete(session_id=session)

    [codex] = fake_codex.runs
    assert codex.interrupted and not codex.closed and codex.played == 0
    assert "call_look" not in codex.answers
    assert len(codex.prompts) == 2
    assert "I mean Dana at Globex." in codex.prompts[1]
    assert [sent["content"] for sent in _events(events, "message.sent")] == [
        "Dana at Globex, then."
    ]


def test_a_message_sent_during_a_codex_tool_call_reuses_the_warm_thread(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool_hold = Hold()
    real_run_tool = codex_turns.run_tool

    async def held_run_tool(run: Any, call: Any, offered: frozenset[str]) -> Any:
        if call.call_id == "call_look":
            await tool_hold.reach()
        async for event in real_run_tool(run, call, offered):
            yield event

    monkeypatch.setattr(codex_turns, "run_tool", held_run_tool)
    fake_codex.turn(Step(Call("SearchRolodex", LOOKUP, "call_look")), Step(_said(ANSWER)))
    fake_codex.turn(Step(_said("Dana at Globex, then.", "call_globex")))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Who is Dana?"})
    tool_hold.wait_reached()

    asked = rpc.send("prompt.submit", {"session_id": session, "text": "I mean Dana at Globex."})
    tool_hold.release()
    assert rpc.answer(asked)["status"] == "steered"
    events = rpc.events_until_complete(session_id=session)

    [codex] = fake_codex.runs
    assert codex.interrupted and not codex.closed
    assert "call_look" in codex.answers
    assert len(codex.prompts) == 2
    assert "I mean Dana at Globex." in codex.prompts[1]
    assert [sent["content"] for sent in _events(events, "message.sent")] == [
        "Dana at Globex, then."
    ]


def test_the_record_and_events_are_shaped_as_a_key_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    on_codex = rpc.call("session.create")["session_id"]
    fake_codex.turn(Step(Call("SearchRolodex", LOOKUP, "look")), Step(_said(ANSWER, "send")))
    codex_events = rpc.submit(on_codex, "Who is Dana?")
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

    assert shape(on_codex) == shape(on_a_key)
    assert kinds(codex_events) == kinds(key_events)


def test_codex_gets_no_key_of_the_engines_and_no_openai_key(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "a-secret-value-12345"
    for name in ("ATLAS_FAKE_SECRET", "OPENAI_API_KEY", "CODEX_API_KEY", "ATLAS_VAULT_KEY"):
        monkeypatch.setenv(name, secret)
    monkeypatch.setenv("CODEX_HOME", "/home/someone/.codex")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp:3128")
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/etc/corp-ca.pem")
    fake_codex.turn(Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    [codex] = fake_codex.runs
    assert secret not in codex.env.values()
    assert not {"OPENAI_API_KEY", "CODEX_API_KEY", "ATLAS_VAULT_KEY"} & set(codex.env)
    assert (codex.env["CODEX_HOME"], codex.env["HOME"], codex.env["PATH"]) == (
        "/home/someone/.codex",
        os.environ["HOME"],
        os.environ["PATH"],
    )
    assert (codex.env["HTTPS_PROXY"], codex.env["NODE_EXTRA_CA_CERTS"]) == (
        "http://proxy.corp:3128",
        "/etc/corp-ca.pem",
    ), "behind a company proxy, Codex reaches OpenAI only through it"


@pytest.mark.parametrize(
    ("account", "said"), [(None, NOT_SIGNED_IN), ("apiKey", ON_AN_API_KEY)], ids=["out", "key"]
)
def test_codex_not_signed_in_with_chatgpt_never_starts_the_turn(
    rpc: Rpc, fake_codex: FakeCodex, account: str | None, said: str
) -> None:
    fake_codex.account = account
    fake_codex.turn(Step(_said(ANSWER)))

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert fake_codex.runs == [] and fake_codex.started
    assert all(codex.thread is None and codex.closed for codex in fake_codex.started)
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == said


def test_the_users_own_codex_runs_the_turn_from_where_its_installer_put_it(
    rpc: Rpc, fake_codex: FakeCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    installed = _codex_in(tmp_path / "home" / ".npm-global" / "bin")
    fake_codex.turn(Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    [codex] = fake_codex.runs
    assert codex.argv[:2] == [str(installed), "app-server"]


def test_with_no_codex_installed_the_turn_never_starts(
    rpc: Rpc, fake_codex: FakeCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(
        codex_subscription,
        "INSTALL_PLACES",
        tuple(place for place in codex_subscription.INSTALL_PLACES if place.startswith("~")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    assert fake_codex.runs == []
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == NOT_INSTALLED
    assert "`codex login`" in NOT_INSTALLED
    assert (
        "`curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release"
        f" {codex_program.KNOWN_GOOD}`"
    ) in NOT_INSTALLED
    assert "npm" not in NOT_INSTALLED


def test_codex_that_wont_start_says_install_it(rpc: Rpc, fake_codex: FakeCodex) -> None:
    async def gone(_argv: list[str], _env: dict[str, str], _cwd: Path) -> Any:
        raise FileNotFoundError("codex")

    codex_app_server.use_server(gone)

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    assert events[-1]["payload"]["error"] == NOT_INSTALLED


def test_user_codex_mcp_servers_plugins_and_apps_are_disabled_per_thread(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.config_mcp_servers = {
        "node_repl": {"command": "/usr/local/bin/node_repl"},
        "my.dotted.mcp": {"command": "/usr/local/bin/other-mcp"},
    }
    fake_codex.config_plugins = {"browser@openai-bundled": {"enabled": True}}
    fake_codex.config_apps = {"some_app": {"enabled": True}}
    fake_codex.turn(Step(_said(ANSWER)))

    rpc.submit(rpc.call("session.create")["session_id"], "Who is Dana?")

    [codex] = fake_codex.runs
    assert codex.thread is not None
    assert codex.thread["config"] == {
        "mcp_servers": {
            "node_repl": {"enabled": False},
            "my.dotted.mcp": {"enabled": False},
        },
        "plugins": {"browser@openai-bundled": {"enabled": False}},
        "apps": {"some_app": {"enabled": False}},
    }


def test_a_tool_of_codexs_own_starting_ends_the_turn_and_logs_mcp_server_and_tool(
    rpc: Rpc, fake_codex: FakeCodex, caplog: pytest.LogCaptureFixture
) -> None:
    fake_codex.turn(
        Step(
            Own(
                "mcpToolCall",
                {"server": "node_repl", "tool": "js", "arguments": {"code": "secret-payload"}},
            )
        ),
        Step(_said("Never said.")),
    )
    session = rpc.call("session.create")["session_id"]

    with caplog.at_level("WARNING", logger="atlas.harness.codex_turns"):
        events = rpc.submit(session, "What's in my home folder?")

    [codex] = fake_codex.runs
    assert codex.interrupted and codex.closed
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == OWN_TOOL
    assert any("mcpToolCall (node_repl.js)" in record.message for record in caplog.records)
    assert not any("secret-payload" in record.message for record in caplog.records)


def test_the_codex_turn_runner_needs_no_claude_extra() -> None:
    assert "claude_agent_sdk" not in codex_turns.__dict__


def test_codex_subscription_applies_chosen_reasoning_effort(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    from atlas.harness.model_apis import OPENAI

    assert OPENAI.effort("max") == "xhigh"
    assert rpc.call("model_key.get")["effort"] == "high"
    for chosen in ("xhigh", "max", "ultra", "medium"):
        assert rpc.call("model_key.set_effort", {"effort": chosen})["effort"] == chosen
        fake_codex.turn(Step(_said(ANSWER)))
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, f"Check on Dana at {chosen}")
        started = fake_codex.runs[-1]
        assert started.models is not None
        assert started.models["models"][0]["default_reasoning_level"] == chosen
        assert f'model_reasoning_effort="{chosen}"' in started.argv


def test_a_codex_turn_that_fails_after_sending_records_the_error_not_the_message(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    ack = "I'll check Wednesday through Tuesday."
    fake_codex.turn(
        Step(Call("SendToUser", {"content": ack}, "call_ack")),
        Step(Own("mcpToolCall", {"server": "node_repl", "tool": "js"})),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Check flights")

    complete = events[-1]["payload"]
    assert complete["status"] == "error"
    assert complete["text"] == ""
    assert complete["error"] == OWN_TOOL
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "failed"
    assert task["result"] == OWN_TOOL
    with connect() as database:
        row = database.execute(
            "SELECT ending, detail FROM runs WHERE session_id = ?", (session,)
        ).fetchone()
    assert row == ("failed", OWN_TOOL)


def test_codex_turn_attaches_relevant_skills_when_embeddings_active(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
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
    fake_codex.turn(Step(_said("Audited the stage gates.")))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Audit the Acme deal stage gates")

    [codex] = fake_codex.runs
    assert codex.thread is not None
    assert RETRIEVED_PER_TURN in codex.thread["baseInstructions"]
    assert "<relevant_skills>" in codex.prompt
    assert "- stage-gate-audit:" in codex.prompt


def test_compose_point_screenshot_reaches_codex_as_image_input_and_survives_follow_up(
    rpc: Rpc, fake_codex: FakeCodex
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
    fake_codex.turn(Step("It shows a red card."))
    fake_codex.turn(Step("Now it shows a blue card."))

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

    first_run = fake_codex.runs[0]
    first_images = [item for item in first_run.inputs if item.get("type") == "image"]
    assert first_images == [{"type": "image", "url": f"data:image/jpeg;base64,{first_jpeg}"}]
    assert "(a picture)" not in "".join(
        str(item.get("text", "")) for item in first_run.inputs if item.get("type") == "text"
    )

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

    second_run = fake_codex.runs[1]
    second_images = [item for item in second_run.inputs if item.get("type") == "image"]
    assert second_images == [
        {"type": "image", "url": f"data:image/jpeg;base64,{first_jpeg}"},
        {"type": "image", "url": f"data:image/jpeg;base64,{second_jpeg}"},
    ]


def test_mid_run_correction_with_picture_reaches_codex_and_persists_to_next_turn(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    import base64
    import io

    from PIL import Image

    from tests.api.message_uploads import upload

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (10, 180, 90)).save(buf, "PNG")
    raw_png = buf.getvalue()
    png = base64.b64encode(raw_png).decode()

    hold = Hold()
    fake_codex.turn(
        Step(hold, Call("SearchRolodex", LOOKUP, "call_look")),
        Step(_said("Initial answer.")),
    )
    fake_codex.turn(Step(_said("Saw the green attachment.")))
    fake_codex.turn(Step(_said("Still remember the green attachment.")))

    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, "shot.png", raw_png, "image/png", 1024 * 1024)
    rpc.call("prompt.submit", {"session_id": session, "text": "Look up Dana"})
    hold.wait_reached()
    rpc.call(
        "prompt.submit",
        {"session_id": session, "text": "Here is the screenshot", "file_ids": [file_id]},
    )
    rpc.events_until_complete(session_id=session)

    codex = fake_codex.runs[0]
    follow_up_images = [item for item in codex.inputs if item.get("type") == "image"]
    assert follow_up_images == [{"type": "image", "url": f"data:image/png;base64,{png}"}]

    clock.now += timedelta(seconds=301)
    rpc.submit(session, "What color was it?")
    next_run = fake_codex.runs[1]
    next_images = [item for item in next_run.inputs if item.get("type") == "image"]
    assert next_images == [{"type": "image", "url": f"data:image/png;base64,{png}"}]


def test_codex_dying_mid_turn_does_not_interrupt_dead_pipe_or_persist_auth_hold(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    sent_methods: list[str] = []

    class DyingServer:
        def __init__(self) -> None:
            self._out: asyncio.Queue[Json | None] = asyncio.Queue()
            self._dead = False

        async def send(self, message: Json) -> None:
            method = str(message.get("method") or "")
            sent_methods.append(method)
            if self._dead:
                raise BrokenPipeError("Codex stdin pipe closed")
            asked = message.get("id")
            match method:
                case "initialize":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"userAgent": "atlas/0.172.0 (Linux; x86_64)"},
                        }
                    )
                case "initialized":
                    pass
                case "account/read":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {
                                "account": {"type": "chatgpt", "planType": "pro"},
                                "requiresOpenaiAuth": True,
                            },
                        }
                    )
                case "config/read":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"config": {"mcp_servers": {}, "plugins": {}, "apps": {}}},
                        }
                    )
                case "thread/start":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"thread": {"id": "thread-1"}, "model": CODEX_MODEL},
                        }
                    )
                case "turn/start":
                    self._out.put_nowait(
                        {
                            "jsonrpc": "2.0",
                            "id": asked,
                            "result": {"turn": {"id": "turn-1", "status": "inProgress"}},
                        }
                    )
                    self._dead = True
                    self._out.put_nowait(None)
                case _:
                    raise AssertionError(f"unexpected method: {method}")

        async def receive(self) -> Json | None:
            return await self._out.get()

        async def close(self) -> None:
            pass

    async def start_dying(_argv: list[str], _env: dict[str, str], _cwd: Path) -> DyingServer:
        return DyingServer()

    codex_app_server.use_server(start_dying)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who is Dana?")

    complete = events[-1]["payload"]
    assert "turn/interrupt" not in sent_methods
    assert complete["status"] == "error"
    assert complete["reason"] == "model_busy"
    assert complete["error"] == NOT_FINISHED
    assert "isn't on this computer" not in str(complete["error"])
    with connect() as database:
        assert model_holds.problem(database) is None
