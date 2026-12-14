"""The 96 user-story cases load whole and run through the engine and its scorer on the fake model
(evals/user-stories/README.md)."""

import asyncio
import importlib.util
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from atlas.api.app import create_app as real_create_app
from atlas.api.event_buffers import EventBuffers
from atlas.store import vault
from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names
from evals.runner import write_report
from evals.scorecard import ingest_report
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SUITE = Path(__file__).parents[2] / "evals" / "user-stories"


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(name, SUITE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def say(content: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, "end_turn": True})


def first_file(body: dict[str, Any]) -> dict[str, Any]:
    [found, *_] = re.findall(r"message_file_id ([\w-]+)\)", json.dumps(body["input"]))
    return {"file_id": found}


def test_every_case_loads_with_its_files_and_current_tool_names() -> None:
    document = module("run").load_cases()

    cases = [case for arc in document["arcs"] for case in arc["cases"]]
    assert [arc["id"] for arc in document["arcs"]] == [f"ARC{n:02}" for n in range(1, 17)]
    assert [case["id"] for case in cases] == [f"H{n:02}" for n in range(1, 97)]
    assert all(case["exact_prompt"].strip() for case in cases)
    assert [
        name
        for case in cases
        for name in case["files"]
        if not (SUITE / "fixtures" / name).is_file()
    ] == []
    named = {
        tool
        for case in cases
        for key in ("uses_any", "avoids")
        for tool in case.get("atlas", {}).get(key, [])
    }
    assert named and named <= set(registered_names()) and not named & set(OLD_TOOL_NAMES)
    assert "{arc}" in document["setup"]


def test_one_arc_runs_through_the_engine_and_is_scored(fake_openai: FakeOpenAI) -> None:
    run = module("run")
    document = run.load_cases()
    fake_openai.reply(say("Ready for your task."))
    fake_openai.reply(ToolCall("ReadMessageFile", first_file))
    fake_openai.reply(
        say("Cedar renews on 12 November at INR 50,000; approval and payment are unknown.")
    )
    for words in (
        "Legal review is still open.",
        "Work from 19 November.",
        "Here's the note.",
        "Annual against annual.",
        "No refund evidence either way.",
    ):
        fake_openai.reply(say(words))

    results = run.run_suite("gpt-6-luna", document, arcs={"ARC02"}, openai=fake_openai.client())

    assert [result["id"] for result in results] == ["H07", "H08", "H09", "H10", "H11", "H12"]
    first, second = results[0], results[1]
    assert first["passed"] and first["tools"] == ["ReadMessageFile", "SendToUser"]
    assert first["messages"] == [
        "Cedar renews on 12 November at INR 50,000; approval and payment are unknown."
    ]
    assert second["problems"] == ["used none of ReadMessageFile"]
    assert second["expected"][0] == "Full current thread is read."
    asked = json.dumps(fake_openai.requests[1]["input"])
    assert "Harness96 synthetic study setup for ARC02" in asked and "crm.json" in asked


def test_a_widget_where_nothing_needed_asking_and_a_tool_named_to_the_user_fail() -> None:
    scoring = module("scoring")
    widget = {
        "type": "widget",
        "widget": {"prompt": "Warm or formal?", "options": [{"label": "Warm"}]},
    }
    turn = scoring.Turn(
        [
            {
                "type": "message.sent",
                "payload": {"tool_call_id": "c1", "content": "I used UpdateMemory."},
            },
            {
                "type": "questions.asked",
                "payload": {"questions": [{"question": "Warm or formal?"}]},
            },
        ],
        [("SendToUser", {"content": "I used UpdateMemory."}), ("SendToUser", widget)],
    )

    result = scoring.verdict(
        {
            "id": "H02",
            "exact_prompt": "Shorter.",
            "expected_observable_evidence": [],
            "failure_modes": [],
            "atlas": {"asks": False},
        },
        turn,
    )

    assert result["problems"] == [
        "named the tool UpdateMemory to the user",
        "asked 'Warm or formal?' where nothing needed asking",
    ]


class _DisconnectFirstSocket:
    """Stall `/ws` after the target `prompt.submit` so Atlas overflows the Outbox (1013)."""

    def __init__(self, app: ASGIApp, *, disconnect_on_submit: int = 2) -> None:
        self._app = app
        self._disconnect_on_submit = disconnect_on_submit
        self.ws_connections = 0
        self.submit_count = 0
        self.closed_codes: list[int] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "websocket":
            await self._app(scope, receive, send)
            return
        self.ws_connections += 1
        target_active = False
        stalled_once = False

        async def wrapped_send(message: Message) -> None:
            nonlocal target_active, stalled_once
            text = str(message.get("text", ""))
            if message["type"] == "websocket.close":
                self.closed_codes.append(int(message.get("code", 1000)))
            elif message["type"] == "websocket.send" and '"status":"streaming"' in text:
                self.submit_count += 1
                if self.submit_count == self._disconnect_on_submit:
                    target_active = True
            elif (
                target_active
                and not stalled_once
                and message["type"] == "websocket.send"
                and '"method":"event"' in text
            ):
                stalled_once = True
                await asyncio.sleep(0.25)
            await send(message)

        await self._app(scope, receive, wrapped_send)


def _single_case_doc(run: Any) -> dict[str, Any]:
    doc = run.load_cases()
    arc = doc["arcs"][0]
    return {**doc, "arcs": [{**arc, "cases": arc["cases"][:1]}]}


def test_profile_sets_and_restores_atlas_vault_key_when_unset(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)

    with run.profile("gpt-6-luna", openai=fake_openai.client()):
        assert os.environ.get("ATLAS_VAULT_KEY")
        assert vault.available() is True

    assert "ATLAS_VAULT_KEY" not in os.environ


def test_run_suite_reconnects_and_replays_after_websocket_1013(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    fake_openai.reply(say("Ready for ARC01."))
    fake_openai.reply(
        say("Thanks for reaching out. We received your request and will review it on Tuesday.")
    )
    wrappers: list[_DisconnectFirstSocket] = []

    def create_small_outbox_app(*args: Any, **kwargs: Any) -> Any:
        kwargs["event_buffers"] = EventBuffers(outbox_events=1, replay_events=64)
        wrapper = _DisconnectFirstSocket(real_create_app(*args, **kwargs))
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr("atlas.api.app.create_app", create_small_outbox_app)

    [result] = run.run_suite("gpt-6-luna", _single_case_doc(run), openai=fake_openai.client())

    assert result["passed"] is True
    assert result["messages"] == [
        "Thanks for reaching out. We received your request and will review it on Tuesday."
    ]
    assert wrappers[0].ws_connections >= 2
    assert 1013 in wrappers[0].closed_codes


def test_run_suite_recovers_turn_messages_and_questions_when_replay_is_truncated(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    doc = run.load_cases()
    arc = doc["arcs"][0]
    case = {**arc["cases"][0], "atlas": {"asks": True}}
    trimmed = {**doc, "arcs": [{**arc, "cases": [case]}]}
    fake_openai.reply(say("Ready for ARC01."))
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "content": "Here is a friendlier draft.",
                "type": "text",
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "widget",
                "widget": {
                    "prompt": "Send this version?",
                    "options": [{"label": "Yes"}, {"label": "No"}],
                },
            },
        )
    )
    wrappers: list[_DisconnectFirstSocket] = []

    def create_tiny_replay_app(*args: Any, **kwargs: Any) -> Any:
        kwargs["event_buffers"] = EventBuffers(outbox_events=1, replay_events=1)
        wrapper = _DisconnectFirstSocket(real_create_app(*args, **kwargs))
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr("atlas.api.app.create_app", create_tiny_replay_app)

    [result] = run.run_suite("gpt-6-luna", trimmed, openai=fake_openai.client())

    assert result["passed"] is True
    assert result["messages"] == ["Here is a friendlier draft."]
    assert result["asked"] == ["Send this version?"]
    assert wrappers[0].ws_connections >= 2
    assert 1013 in wrappers[0].closed_codes


def test_run_suite_respects_limit_and_report_ingests_into_scorecard(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    fake_openai.reply(say("Ready for ARC01."))
    fake_openai.reply(say("We got your request and will take a look on Tuesday."))

    results = run.run_suite(
        "gpt-6-luna", run.load_cases(), arcs={"ARC01"}, limit=1, openai=fake_openai.client()
    )

    assert [result["id"] for result in results] == ["H01"]
    assert results[0]["passed"] is True
    write_report(tmp_path, "gpt-6-luna+smoke", results)
    [report_path] = list((tmp_path / "results").glob("*.json"))
    metrics = ingest_report("user_stories", report_path)
    assert (metrics.tasks, metrics.runs, metrics.pass_rate) == (1, 1, 1.0)
    assert metrics.raw["grading_scope"] == "mechanical_rules_only_until_phase3_rubric"


def test_run_suite_handles_fresh_chat_case_without_4004_no_session(
    fake_openai: FakeOpenAI,
) -> None:
    run = module("run")
    doc = run.load_cases()
    arc = doc["arcs"][0]
    fresh_case = {**arc["cases"][0], "fresh_chat": True}
    trimmed = {**doc, "arcs": [{**arc, "cases": [fresh_case]}]}
    fake_openai.reply(say("Ready for ARC01."))
    fake_openai.reply(say("Thanks for reaching out; we will review this Tuesday."))

    [result] = run.run_suite("gpt-6-luna", trimmed, openai=fake_openai.client())

    assert result["passed"] is True
    assert result["messages"] == ["Thanks for reaching out; we will review this Tuesday."]
