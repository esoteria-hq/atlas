"""The model relay's Messages API door, for a coding job on the user's own Anthropic or
OpenRouter key."""

import base64
import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from atlas import config
from atlas.harness import own_model
from atlas.store import coding_job_tokens, model_keys, tasks, usage
from tests.api.test_model_relay import NOW, opencode_asks, relay_call, streamed_events
from tests.api.test_model_relay import database as database
from tests.api.test_model_relay import job_task as job_task
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_openai import FakeOpenAI

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
CLAUDE_MODEL = "claude-sonnet-5-5"
BASH = {
    "name": "bash",
    "description": "Run a command",
    "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}},
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def claude_key(database: sqlite3.Connection) -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY})
    own_model.use_http(fake)
    model_keys.save(database, "anthropic", CLAUDE_MODEL, SecretStr(CLAUDE_KEY), now=NOW)
    yield fake
    own_model.use_http(None)


def _messages(browser: TestClient, token: str, **more: Any) -> Any:
    body = {
        "model": "coding",
        "max_tokens": 32_000,
        "messages": [{"role": "user", "content": "Fix the login bug in app.py"}],
        "tools": [BASH],
        "stream": True,
        **more,
    }
    return browser.post(
        f"/model-relay/{config.profile_name()}/v1/messages",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )


def test_the_relay_passes_the_messages_api_through_on_the_users_key_at_no_cost(
    browser: TestClient,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-claude", task_id=job_task.id, now=NOW)
    claude_key.reply("Fixed ", "on your key.")

    answer = _messages(browser, token)

    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"].startswith("text/event-stream")
    events = streamed_events(answer)
    said = [e["delta"]["text"] for e in events if e["type"] == "content_block_delta"]
    assert "".join(said) == "Fixed on your key."
    assert [events[0]["type"], events[-1]["type"]] == ["message_start", "message_stop"]
    headers, sent = claude_key.requests[-1]
    assert headers["x-api-key"] == CLAUDE_KEY
    assert sent["model"] == CLAUDE_MODEL and sent["tools"] == [BASH]
    assert sent["messages"] == [{"role": "user", "content": "Fix the login bug in app.py"}]
    (call,) = usage.calls_of(database, "coding_job")
    assert call.model == CLAUDE_MODEL and call.usage.cost_usd == 0
    assert (call.usage.input_tokens, call.usage.cached_tokens) == (120, 80)
    assert call.usage.output_tokens == 42
    traced = database.execute("SELECT kind, status FROM trace_calls").fetchall()
    assert [tuple(row) for row in traced] == [("coding_job", "answered")]


def test_the_relay_forwards_messages_cache_control_and_output_config(
    browser: TestClient,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-cache", task_id=job_task.id, now=NOW)
    claude_key.reply("Cached.")

    answer = _messages(
        browser,
        token,
        cache_control={"type": "ephemeral"},
        output_config={"effort": "medium"},
    )

    assert answer.status_code == 200, answer.text
    _, sent = claude_key.requests[-1]
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["output_config"] == {"effort": "medium"}


@pytest.mark.parametrize(
    "tool",
    [
        {"type": "web_search_20250305", "name": "web_search"},
        {**BASH, "type": "custom", "mcp_server": "https://example.com/mcp"},
        {**BASH, "eager_input_streaming": "yes"},
    ],
)
def test_any_tool_but_a_plain_one_is_refused_with_nothing_sent(
    browser: TestClient,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    tool: dict[str, Any],
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-claude-2", task_id=job_task.id, now=NOW)

    answer = _messages(browser, token, tools=[BASH, tool])

    assert answer.status_code == 400
    assert claude_key.requests == []


def test_the_relay_accepts_pi_eager_input_streaming_flag_on_plain_tools(
    browser: TestClient,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-pi-eager", task_id=job_task.id, now=NOW)
    claude_key.reply("Streamed.")
    pi_tool = {**BASH, "eager_input_streaming": True}

    answer = _messages(browser, token, tools=[pi_tool])

    assert answer.status_code == 200, answer.text
    _, sent = claude_key.requests[-1]
    assert sent["tools"] == [pi_tool]


def test_a_wrong_token_gets_nothing(browser: TestClient, claude_key: FakeProviders) -> None:
    answer = _messages(browser, "not-a-jobs-token")

    assert answer.status_code == 401
    assert claude_key.requests == []


def test_the_relay_accepts_x_api_key_header_and_rejects_invalid_key(
    browser: TestClient,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-pi-xkey", task_id=job_task.id, now=NOW)
    claude_key.reply("Relayed ", "via x-api-key.")
    body = {
        "model": "coding",
        "max_tokens": 32_000,
        "messages": [{"role": "user", "content": "Fix the login bug in app.py"}],
        "tools": [BASH],
        "stream": True,
    }
    url = f"/model-relay/{config.profile_name()}/v1/messages"

    ok = browser.post(url, json=body, headers={"x-api-key": f"  {token}  "})
    assert ok.status_code == 200, ok.text
    events = streamed_events(ok)
    said = [e["delta"]["text"] for e in events if e["type"] == "content_block_delta"]
    assert "".join(said) == "Relayed via x-api-key."
    assert len(claude_key.requests) == 1

    bad = browser.post(url, json=body, headers={"x-api-key": "wrong-token"})
    assert bad.status_code == 401
    blank = browser.post(url, json=body, headers={"x-api-key": "   "})
    assert blank.status_code == 401
    assert len(claude_key.requests) == 1


def test_a_job_on_the_responses_api_goes_on_the_key_files_key_beside_an_anthropic_key(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    claude_key: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    token = coding_job_tokens.mint(database, job_id="job-cloud", task_id=job_task.id, now=NOW)
    fake_openai.reply("Done.")

    answer = relay_call(browser, token, opencode_asks())

    assert answer.status_code == 200, answer.text
    assert fake_openai.requests[-1]["model"] == "gpt-6-luna"
    assert claude_key.requests == []


def test_cloud_computer_coding_wire_uses_messages_on_an_anthropic_key(
    database: sqlite3.Connection,
    claude_key: FakeProviders,
) -> None:
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.integrations.cloud_computer_coding import ModelRelay

    transport = OpenAITransport(None, model="gpt-6-luna", profile="dana", database=database)
    assert transport.coding_wire(messages=True) == "messages"
    relay = ModelRelay("https://atlas.example/model-relay/dana/v1", "t" * 24, wire="messages")
    assert relay.wire == "messages"
