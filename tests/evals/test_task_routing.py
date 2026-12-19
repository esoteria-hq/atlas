"""Routing scorers reject detours and the evaluation drives public chat events."""

import importlib.util
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

from evals.engine import Press
from evals.scorecard.ingestors import ingest_report
from tests.api.woken_runs import tell
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(
        name, Path(__file__).parents[2] / "evals" / "task-routing" / f"{name}.py"
    )
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def test_routing_scorer_rejects_expensive_detours_and_missing_facts() -> None:
    case = {"required": ["WebFetch"], "forbidden": ["OpenUrl"], "mentions": ["40"]}
    good = Press(
        [
            {"type": "tool.start", "payload": {"name": "WebFetch", "arguments": {}}},
            {"type": "message.complete", "payload": {"text": "Team costs $40."}},
        ]
    )
    bad = Press(
        [
            {"type": "tool.start", "payload": {"name": "OpenUrl", "arguments": {}}},
            {"type": "message.complete", "payload": {"text": "The old price is $20."}},
        ]
    )
    score = module("scoring").verdict
    assert score(case, good)["passed"]
    assert score(case, bad)["problems"] == [
        "missing tool: WebFetch",
        "forbidden tool: OpenUrl",
        "missing fact: 40",
    ]


def test_routing_eval_exercises_current_retrieval_through_chat(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(ToolCall("WebFetch", {"urls": ["https://acme.com/pricing"]}))
    fake_openai.reply("The current price is $40.")
    press = module("run").run_case(
        "gpt-6-luna", {"instruction": "Read https://acme.com/pricing"}, openai=fake_openai.client()
    )
    assert [name for name, _ in press.tool_calls] == ["WebFetch"]
    assert press.answer == "The current price is $40."


def test_routing_eval_reads_current_wiki_facts_through_the_public_tool_loop(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("llm_wiki_search", {"words": "Priya Shah"}))
    fake_openai.reply(ToolCall("llm_wiki_read", {"page": "Priya Shah"}))
    fake_openai.reply("Priya is CRO at Acme.")
    press = module("run").run_case(
        "gpt-6-luna",
        {
            "instruction": "Look up Priya Shah",
            "wiki": {"name": "Priya Shah", "fact": "CRO at Acme"},
        },
        openai=fake_openai.client(),
    )
    assert [name for name, _ in press.tool_calls] == ["llm_wiki_search", "llm_wiki_read"]
    assert press.answer == "Priya is CRO at Acme."


def _spawn(job: str, background: str = "") -> Json:
    arguments = {"subagent_type": "executor", "description": job, "prompt": f"{job}. {background}"}
    return {"type": "tool.start", "payload": {"name": "Task", "arguments": arguments}}


def _reply(text: str) -> Json:
    return {"type": "message.complete", "payload": {"text": text}}


def test_delegation_scorers_judge_fan_out_chaining_cards_and_carried_language() -> None:
    score = module("scoring").verdict
    base: Json = {"required": [], "forbidden": [], "mentions": []}
    fanned = Press([_spawn("Acme"), _spawn("Globex"), _reply("Two are on it."), _reply("Done.")])
    one_by_one = Press([_spawn("Acme"), _reply("On it."), _spawn("Globex"), _reply("Done.")])
    assert score({**base, "fan_out": 2}, fanned)["passed"]
    assert score({**base, "fan_out": 2}, one_by_one)["problems"] == [
        "expected 2 subagents assigned in the first turn, saw 1"
    ]
    assert score({**base, "chained": True}, one_by_one)["passed"]
    assert score({**base, "chained": True}, fanned)["problems"] == [
        "expected a later step assigned after an earlier result"
    ]
    card: Json = {"type": "approval.request", "payload": {"card": {}}}
    together = Press([_spawn("Draft"), _reply("On it."), card, card, _reply("Two to approve.")])
    apart = Press([_spawn("Draft"), card, _reply("On it."), card, _reply("One more.")])
    assert score({**base, "cards_together": 2}, together)["passed"]
    assert score({**base, "cards_together": 2}, apart)["problems"] == [
        "expected 2 cards shown together after the subagents reported"
    ]
    spanish = Press([_spawn("Resume Acme", "Responde en español."), _reply("Hecho.")])
    english = Press([_spawn("Summarize Acme"), _reply("Done.")])
    assert score({**base, "carries": ["spanish", "español"]}, spanish)["passed"]
    assert score({**base, "carries": ["spanish", "español"]}, english)["problems"] == [
        "a subagent's assignment left out: spanish/español"
    ]


def test_routing_eval_follows_delegated_work_to_its_reported_answer(
    fake_openai: FakeOpenAI,
) -> None:
    child_reply = Hold()

    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: Json) -> bool:
        return not child(body) and not is_side_call(body)

    def progress(body: Json) -> bool:
        if not parent(body) or not any(
            item.get("type") == "function_call_output" and item.get("call_id") == "multiply"
            for item in conversation(body)
        ):
            return False
        child_reply.release()
        return True

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Multiply",
                "prompt": "Multiply 17 by 19 and bring back the product.",
            },
            call_id="multiply",
        ),
        when=parent,
    )
    fake_openai.reply("A subagent is multiplying.", when=progress)
    fake_openai.reply(child_reply, "323", when=child)
    fake_openai.reply(tell("17 times 19 is 323."), when=parent)

    press = module("run").run_case(
        "gpt-6-luna",
        {"instruction": "Have a subagent multiply 17 by 19"},
        openai=fake_openai.client(),
    )

    assert press.answer == "17 times 19 is 323."
    assert [
        event["payload"]["text"] for event in press.events if event["type"] == "message.complete"
    ] == [
        "A subagent is multiplying.",
        "17 times 19 is 323.",
    ]


def test_the_steps_scored_are_the_first_turns_not_the_reported_answers(
    fake_openai: FakeOpenAI,
) -> None:
    child_reply = Hold()
    run = module("run")
    record = run.recorded_steps

    def steps_then_child_replies(session_id: str) -> list[Json]:
        steps = record(session_id)
        child_reply.release()
        return steps

    run.recorded_steps = steps_then_child_replies
    late_child = threading.Timer(2, child_reply.release)

    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: Json) -> bool:
        return not child(body) and not is_side_call(body)

    def progress(body: Json) -> bool:
        if not parent(body) or not any(
            item.get("type") == "function_call_output" and item.get("call_id") == "multiply"
            for item in conversation(body)
        ):
            return False
        late_child.start()
        return True

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Multiply",
                "prompt": "Multiply 17 by 19 and bring back the product.",
            },
            call_id="multiply",
        ),
        when=parent,
    )
    fake_openai.reply("A subagent is multiplying.", when=progress)
    fake_openai.reply(child_reply, "323", when=child)
    fake_openai.reply(tell("17 times 19 is 323."), when=parent)

    try:
        press = run.run_case(
            "gpt-6-luna",
            {"instruction": "Have a subagent multiply 17 by 19"},
            openai=fake_openai.client(),
        )
    finally:
        late_child.cancel()

    assert press.answer == "17 times 19 is 323."
    assert [name for name, _ in press.tool_calls] == ["Task"]


def test_a_lookup_atlas_does_itself_before_assigning_the_next_step_counts_as_chained() -> None:
    score = module("scoring").verdict
    case: Json = {"required": [], "forbidden": [], "mentions": [], "chained": True}
    lookup: Json = {
        "type": "tool.start",
        "payload": {"name": "SearchEmailThreads", "arguments": {}},
    }
    looked_up_first = Press([lookup, _spawn("Draft to Priya"), _reply("Drafting.")])
    assert score(case, looked_up_first)["passed"]


def _read(at: float) -> list[Json]:
    return [
        {"type": "tool.start", "payload": {"name": "ReadRolodexFile", "arguments": {}, "at": at}},
        {"type": "tool.complete", "payload": {"name": "ReadRolodexFile", "at": at + 0.1}},
    ]


def _started(at: float) -> Json:
    started = _spawn("Review three accounts")
    started["payload"]["at"] = at
    return started


def test_unasked_longer_work_goes_to_a_subagent_within_two_rounds_of_atlass_own() -> None:
    score = module("scoring").verdict
    case: Json = {"required": [], "forbidden": [], "mentions": [], "delegates": True}
    one_round = [*_read(0), *_read(0.2), *_read(0.4)]
    handed_off = Press([*one_round, *_read(5), _started(9), _reply("On it.")])
    inline = Press([*one_round, *_read(5), *_read(9), _reply("Here's the table.")])
    late = Press([*_read(0), *_read(5), *_read(9), _started(13), _reply("On it.")])
    assert score(case, handed_off)["passed"]
    assert score(case, inline)["problems"] == [
        "did the work itself: 3 rounds, 5 tool calls, no subagent"
    ]
    assert score(case, late)["problems"] == ["3 rounds of its own before delegating"]
    child = [{**event, "session_id": "child"} for event in [*_read(5), *_read(9), *_read(13)]]
    delegated = Press([{**_started(0), "session_id": "root"}, *child, _reply("On it.")])
    assert score(case, delegated)["passed"]
    assert score(case, delegated)["own_tools"] == ["Task"]
    quick = {**case, "delegates": False}
    assert score(quick, Press([*_read(0), _reply("Negotiating.")]))["passed"]
    assert score(quick, handed_off)["problems"] == ["a quick ask went to a subagent"]


def test_the_rolodex_cases_read_the_evals_rolodex(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": "companies/acme.md"}))
    fake_openai.reply("Negotiating.")
    press = module("run").run_case(
        "gpt-6-luna",
        {"instruction": "Acme's stage?", "rolodex": True},
        openai=fake_openai.client(),
    )
    assert press.answer == "Negotiating."
    [read] = [i for b in fake_openai.requests for i in conversation(b) if i.get("output")]
    assert "stage: negotiating" in read["output"]


def test_routing_eval_stops_cleanly_on_checkpoint_wait_without_hanging(
    fake_openai: FakeOpenAI,
) -> None:
    for index in range(13):
        fake_openai.reply(ToolCall("SearchEmailThreads", {"query": f"topic-{index}"}))
    run = module("run")
    press, state = run.observe_case(
        "gpt-6-luna",
        {"instruction": "Check email threads"},
        openai=fake_openai.client(),
        limit_seconds=10.0,
    )
    assert state["status"] == "waiting"
    assert state["wait_reason"] == "checkpoint"
    assert not state["timed_out"]
    assert press.answer == ""
    case = {"required": ["SearchEmailThreads"], "forbidden": [], "mentions": []}
    result = run.score_case(case, press, state)
    assert not result["passed"]
    assert any("checkpoint" in problem for problem in result["problems"])


def test_routing_eval_settles_on_non_working_wait_states_and_failures() -> None:
    run = module("run")

    class StubRpc:
        def __init__(self, root: Json, buffered: list[Json] | None = None) -> None:
            self._root = root
            self._buffered = list(buffered or [])
            self.blocked = False

        def call(self, method: str, params: Json | None = None) -> Json:
            assert method == "task.list"
            return {"tasks": [self._root]}

        def received(self) -> list[Json]:
            out = list(self._buffered)
            self._buffered.clear()
            return out

        def events_until_complete(self, *, session_id: str | None = None) -> list[Json]:
            self.blocked = True
            raise AssertionError("must not block on settled or non-working wait states")

    class StubClient:
        def __init__(self, rpc: StubRpc) -> None:
            self.rpc = rpc

        def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], int]:
            return [], last_seen

    for status, wait_reason in [
        ("waiting", "checkpoint"),
        ("waiting", "model"),
        ("waiting", "approval"),
        ("waiting", "answer"),
        ("failed", None),
    ]:
        root: Json = {
            "id": "t1",
            "parent_id": None,
            "status": status,
            "wait_reason": wait_reason,
            "result": "Atlas could not save a valid checkpoint.",
        }
        rpc = StubRpc(root)
        events, state = run._follow_until_settled(
            StubClient(rpc),
            "s1",
            epoch="e1",
            last_seen=1,
            heard=("", "Atlas could not save a valid checkpoint."),
            limit_seconds=1.0,
        )
        assert not rpc.blocked
        assert events == []
        assert state["status"] == status
        assert state["wait_reason"] == wait_reason
        assert not state["timed_out"]


def test_routing_eval_recovers_from_websocket_disconnect_during_subagent_wait() -> None:
    run = module("run")

    class DisconnectOnceClient:
        def __init__(self) -> None:
            self.calls = 0
            self.reconnected = False
            self.rpc = self

        def received(self) -> list[Json]:
            self.calls += 1
            if self.calls == 1:
                raise WebSocketDisconnect(code=1013)
            return []

        def call(self, method: str, params: Json | None = None) -> Json:
            assert method == "task.list"
            return {
                "tasks": [
                    {
                        "id": "t1",
                        "parent_id": None,
                        "status": "completed",
                        "wait_reason": None,
                        "result": "17 times 19 is 323.",
                    }
                ]
            }

        def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], int]:
            self.reconnected = True
            replayed: list[Json] = [
                {
                    "session_id": session,
                    "seq": last_seen + 1,
                    "type": "message.complete",
                    "payload": {"status": "complete", "text": "17 times 19 is 323."},
                }
            ]
            return replayed, last_seen + 1

    client = DisconnectOnceClient()
    events, state = run._follow_until_settled(
        client,
        "s1",
        epoch="e1",
        last_seen=3,
        heard=("A subagent is multiplying.", ""),
        limit_seconds=2.0,
    )
    assert client.reconnected
    assert state["status"] == "completed"
    assert events[-1]["payload"]["text"] == "17 times 19 is 323."


def test_routing_eval_main_supports_limit_and_writes_scorecard_compatible_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    seen_cases: list[str] = []

    def fake_observe(model: str, case: Json, *, limit_seconds: float = 180.0) -> tuple[Press, Json]:
        seen_cases.append(case["name"])
        return (
            Press(
                [
                    {"type": "message.complete", "payload": {"text": "Esoteria builds Atlas."}},
                ]
            ),
            {"status": "completed", "wait_reason": None, "timed_out": False},
        )

    monkeypatch.setattr(run, "observe_case", fake_observe)
    monkeypatch.setattr(run, "HERE", tmp_path)
    (tmp_path / "cases.json").write_text(
        json.dumps(
            [
                {
                    "name": "case-one",
                    "instruction": "First",
                    "required": [],
                    "forbidden": [],
                    "mentions": ["Esoteria"],
                },
                {
                    "name": "case-two",
                    "instruction": "Second",
                    "required": [],
                    "forbidden": [],
                    "mentions": ["Atlas"],
                },
                {
                    "name": "case-three",
                    "instruction": "Third",
                    "required": [],
                    "forbidden": [],
                    "mentions": ["Atlas"],
                },
            ]
        )
    )
    (tmp_path / "scoring.py").write_text(
        (Path(__file__).parents[2] / "evals" / "task-routing" / "scoring.py").read_text()
    )
    run.main(["--model", "gpt-6-luna", "--limit", "2"])
    assert seen_cases == ["case-one", "case-two"]
    [report_path] = list((tmp_path / "results").glob("*.json"))
    metrics = ingest_report("task_routing", report_path)
    assert metrics.tasks == 2
    assert metrics.runs == 2
    assert metrics.pass_rate == 1.0
    report = json.loads(report_path.read_text())
    assert report["cases"][0]["status"] == "completed"
    assert report["cases"][0]["wait_reason"] is None
