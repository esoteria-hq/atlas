"""The model relay: Atlas's coding agent on the cloud computer calls Atlas's default model through
the engine with its coding job's token, never a model key of its own; the call counts against the
job's task and is traced as a run's are, and a wrong or revoked token gets nothing."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.store import coding_job_tokens, tasks, usage
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NOW = 1_794_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def job_task(database: sqlite3.Connection) -> tasks.Task:
    """The chat task that launched the coding job."""
    create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=NOW)
    message_id = add_message(database, "chat-1", Message("user", "Fix the login bug"), now=NOW)
    return tasks.begin(
        database,
        session_id="chat-1",
        message_id=message_id,
        instruction="Fix the login bug",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )


def relay_call(browser: TestClient, token: str | None, body: dict[str, Any]) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return browser.post(
        f"/model-relay/{config.profile_name()}/v1/responses", json=body, headers=headers
    )


def opencode_asks(**more: Any) -> dict[str, Any]:
    """What OpenCode sends: its own model name, the conversation, streamed."""
    return {
        "model": "coding",
        "input": [{"role": "user", "content": "Fix the login bug in app.py"}],
        "stream": True,
        **more,
    }


def streamed_events(answer: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line.removeprefix("data: "))
        for line in answer.text.splitlines()
        if line.startswith("data: ") and line != "data: [DONE]"
    ]


def test_a_coding_jobs_token_reaches_atlass_default_model(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-1", task_id=job_task.id, now=NOW)
    fake_openai.reply("I fixed it.")

    answer = relay_call(browser, token, opencode_asks())

    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"].startswith("text/event-stream")
    events = streamed_events(answer)
    assert "".join(e["delta"] for e in events if e["type"] == "response.output_text.delta") == (
        "I fixed it."
    )
    assert events[-1]["type"] == "response.completed"
    sent = fake_openai.requests[-1]
    # The configured model, whatever name OpenCode gave it, and nothing stored at the API.
    assert sent["model"] == "gpt-6-luna"
    assert sent["store"] is False
    assert sent["input"] == [{"role": "user", "content": "Fix the login bug in app.py"}]


@pytest.fixture
def deepseek_default(shipped_models: Path) -> None:
    """models.yaml's default model moved to DeepSeek before the engine starts."""
    models = paths.models_file()
    settings = yaml.safe_load(models.read_text())
    settings["llm"]["model"] = "deepseek-flash"
    models.write_text(yaml.safe_dump(settings))


def test_the_relay_follows_the_default_model_when_it_changes(
    deepseek_default: None,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-2", task_id=job_task.id, now=NOW)
    fake_openai.reply("Done.")
    history = [
        {"role": "user", "content": "Run the tests"},
        {"type": "function_call", "call_id": "call_1", "name": "bash", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "call_1", "output": "ok"},
    ]

    answer = relay_call(browser, token, opencode_asks(input=history))

    assert answer.status_code == 200, answer.text
    sent = fake_openai.requests[-1]
    assert sent["model"] == "deepseek-flash"
    # DeepSeek refuses a call sent back without its reasoning, which OpenCode doesn't keep.
    kinds = [item.get("type", "message") for item in sent["input"]]
    assert kinds == ["message", "reasoning", "function_call", "function_call_output"]
    assert sent["reasoning"]["effort"] == "high"


def test_the_placeholder_thought_leads_a_turn_that_says_something_before_its_calls(
    deepseek_default: None,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    # OpenCode 2 sends a turn's words before its calls; DeepSeek refused the turn ("The
    # `reasoning_text` in the thinking mode must be passed back") with the thought after them.
    token = coding_job_tokens.mint(database, job_id="job-3", task_id=job_task.id, now=NOW)
    fake_openai.reply("Done.")
    said = {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "Looking."}],
    }
    history = [
        {"role": "user", "content": "Run the tests"},
        said,
        {"type": "function_call", "call_id": "call_1", "name": "bash", "arguments": "{}"},
        {"type": "function_call", "call_id": "call_2", "name": "bash", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "call_1", "output": "ok"},
        {"type": "function_call_output", "call_id": "call_2", "output": "ok"},
        said,
        {"type": "function_call", "call_id": "call_3", "name": "bash", "arguments": "{}"},
    ]

    answer = relay_call(browser, token, opencode_asks(input=history))

    assert answer.status_code == 200, answer.text
    kinds = [item.get("type", "message") for item in fake_openai.requests[-1]["input"]]
    assert kinds == [
        "message",
        "reasoning",
        "message",
        "function_call",
        "function_call",
        "function_call_output",
        "function_call_output",
        "reasoning",
        "message",
        "function_call",
    ]


def test_a_turn_that_only_says_something_is_sent_back_with_a_thought_too(
    deepseek_default: None,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    # DeepSeek refused a coding job whose model answered in words alone ("The `reasoning_text`
    # in the thinking mode must be passed back"): a turn with no call needs its thought too.
    token = coding_job_tokens.mint(database, job_id="job-4", task_id=job_task.id, now=NOW)
    fake_openai.reply("Done.")

    def said(text: str) -> dict[str, Any]:
        return {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": text}],
        }

    history = [
        {"role": "user", "content": "Run the tests, but first state your plan"},
        said("My plan: run pytest."),
        {"role": "user", "content": "Go on"},
        {"type": "function_call", "call_id": "call_1", "name": "bash", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "call_1", "output": "ok"},
        said("They pass."),
    ]

    answer = relay_call(browser, token, opencode_asks(input=history))

    assert answer.status_code == 200, answer.text
    sent = fake_openai.requests[-1]["input"]
    assert [item.get("type", "message") for item in sent] == [
        "message",
        "reasoning",
        "message",
        "message",
        "reasoning",
        "function_call",
        "function_call_output",
        "reasoning",
        "message",
    ]
    thoughts = [item["id"] for item in sent if item.get("type") == "reasoning"]
    assert len(set(thoughts)) == len(thoughts), thoughts


def test_a_wrong_or_revoked_token_gets_nothing(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-3", task_id=job_task.id, now=NOW)
    coding_job_tokens.revoke(database, job_id="job-3", now=NOW + 60)

    assert relay_call(browser, token, opencode_asks()).status_code == 401
    assert relay_call(browser, "not-a-token", opencode_asks()).status_code == 401
    assert relay_call(browser, None, opencode_asks()).status_code == 401
    other = browser.post(
        "/model-relay/someone-else/v1/responses",
        json=opencode_asks(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert other.status_code == 404
    assert fake_openai.requests == []


def test_a_call_counts_against_the_jobs_task_and_is_traced(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-4", task_id=job_task.id, now=NOW)
    fake_openai.reply("Looked.")

    assert relay_call(browser, token, opencode_asks()).status_code == 200

    (call,) = usage.calls_of(database, "coding_job")
    assert call.model == "gpt-6-luna"
    assert call.usage.input_tokens + call.usage.cached_tokens == 100
    spent = tasks.find(database, job_task.id)
    assert spent is not None and spent.spent_usd > 0
    traced = database.execute("SELECT kind, status FROM trace_calls").fetchall()
    assert [tuple(row) for row in traced] == [("coding_job", "answered")]


def test_a_stopped_task_gets_no_more_calls(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-5", task_id=job_task.id, now=NOW)
    tasks.stop(database, job_task.id, now=NOW + 1)

    answer = relay_call(browser, token, opencode_asks())

    # The user's Stop ends the tokens of the task's coding jobs (`store.coding_jobs.drop`).
    assert answer.status_code == 401
    assert fake_openai.requests == []


BASH = {
    "type": "function",
    "name": "bash",
    "description": "Run a shell command.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}},
    "strict": False,
}


def test_plain_function_tools_are_relayed(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-6", task_id=job_task.id, now=NOW)
    fake_openai.reply("Ran it.")

    answer = relay_call(browser, token, opencode_asks(tools=[BASH], tool_choice="auto"))

    assert answer.status_code == 200, answer.text
    assert fake_openai.requests[-1]["tools"] == [BASH]


@pytest.mark.parametrize(
    "more",
    [
        # The API's own tools act on the API's side: searching the web, running code, reaching
        # an MCP server or a computer, all on Atlas's key.
        {"tools": [BASH, {"type": "web_search"}]},
        {"tools": [{"type": "mcp", "server_label": "x", "server_url": "https://x.example"}]},
        {"tools": [{"type": "code_interpreter", "container": {"type": "auto"}}]},
        {"tools": [{"type": "custom", "name": "apply_patch"}]},
        {"tools": [{**BASH, "server_url": "https://x.example"}]},
        {"tools": [BASH], "tool_choice": {"type": "web_search"}},
        {"tools": "web_search"},
    ],
)
def test_any_tool_but_a_plain_function_is_refused_with_nothing_sent(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    more: dict[str, Any],
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-7", task_id=job_task.id, now=NOW)

    answer = relay_call(browser, token, opencode_asks(**more))

    assert answer.status_code == 400
    assert answer.json()["error"]["message"] == "Only plain function tools are relayed."
    assert fake_openai.requests == []


def test_a_token_lapses_minutes_after_it_was_minted_unless_renewed(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    clock: MovableClock,
) -> None:
    minted = clock.now
    token = coding_job_tokens.mint(
        database, job_id="job-8", task_id=job_task.id, now=minted.timestamp()
    )
    fake_openai.reply("Still here.")

    clock.now = minted + timedelta(minutes=14)
    assert relay_call(browser, token, opencode_asks()).status_code == 200

    clock.now = minted + timedelta(minutes=15, seconds=1)
    assert relay_call(browser, token, opencode_asks()).status_code == 401
    # The engine seeing its job working again brings a lapsed token back (a Mac back from sleep);
    # a revoked one stays ended.
    coding_job_tokens.renew(database, job_ids=["job-8"], now=clock.now.timestamp())
    fake_openai.reply("Back again.")
    assert relay_call(browser, token, opencode_asks()).status_code == 200
    coding_job_tokens.revoke(database, job_id="job-8", now=clock.now.timestamp())
    coding_job_tokens.renew(database, job_ids=["job-8"], now=clock.now.timestamp())
    assert relay_call(browser, token, opencode_asks()).status_code == 401
    assert len(fake_openai.requests) == 2


def test_a_used_up_model_allowance_refuses_the_call_with_nothing_sent(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-9", task_id=job_task.id, now=NOW)
    config.save_model_allowance(used_up=True)

    answer = relay_call(browser, token, opencode_asks())

    assert answer.status_code == 402
    assert "free week's AI allowance is used up" in answer.text
    assert fake_openai.requests == []
