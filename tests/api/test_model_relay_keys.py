"""Whose key the model relay calls the model on: the one a run of the user's would take, their
own key from Settings › Language while it works, else the key file's."""

import base64
import sqlite3
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from atlas import config
from atlas.harness import own_model
from atlas.store import coding_job_tokens, model_keys, tasks, usage
from tests.api.rep_client import rep_client
from tests.api.test_model_relay import NOW, opencode_asks, relay_call, streamed_events
from tests.api.test_model_relay import database as database
from tests.api.test_model_relay import job_task as job_task
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_openai import FakeOpenAI

OPENAI_KEY = "sk-proj-the-users-own-openai-key"
OWN_MODEL = "gpt-5.6-luna"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers(fake_openai: FakeOpenAI) -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={OPENAI_KEY}, openai=fake_openai)
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def test_with_the_users_own_key_the_relay_calls_their_model_at_no_cost_to_esoteria(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    providers: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    model_keys.save(database, "openai", OWN_MODEL, SecretStr(OPENAI_KEY), now=NOW)
    token = coding_job_tokens.mint(database, job_id="job-own", task_id=job_task.id, now=NOW)
    fake_openai.reply("Fixed on your key.")

    answer = relay_call(browser, token, opencode_asks())

    assert answer.status_code == 200, answer.text
    said = [
        e["delta"] for e in streamed_events(answer) if e["type"] == "response.output_text.delta"
    ]
    assert "".join(said) == "Fixed on your key."
    assert fake_openai.requests[-1]["model"] == OWN_MODEL
    (call,) = usage.calls_of(database, "coding_job")
    assert call.model == OWN_MODEL and call.usage.cost_usd == 0
    spent = tasks.find(database, job_task.id)
    assert spent is not None and spent.spent_usd == 0


def test_a_used_up_model_allowance_holds_no_call_on_the_users_own_key(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    providers: FakeProviders,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    model_keys.save(database, "openai", OWN_MODEL, SecretStr(OPENAI_KEY), now=NOW)
    token = coding_job_tokens.mint(database, job_id="job-own-2", task_id=job_task.id, now=NOW)
    config.save_model_allowance(used_up=True)
    fake_openai.reply("Done.")

    answer = relay_call(browser, token, opencode_asks())

    assert answer.status_code == 200, answer.text
    assert fake_openai.requests[-1]["model"] == OWN_MODEL


@pytest.mark.parametrize(("choice", "plan"), [("claude", "Claude"), ("chatgpt", "ChatGPT")])
def test_on_a_subscription_with_no_key_a_coding_jobs_call_says_coding_needs_a_key(
    monkeypatch: pytest.MonkeyPatch,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    choice: str,
    plan: str,
) -> None:
    from atlas.api.app import create_app

    for name in ("OPENAI_API_KEY", "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    config.save_line("model", f"{choice}-subscription")

    with rep_client(create_app()) as engine:
        now = time.time()
        token = coding_job_tokens.mint(database, job_id="job-plan", task_id=job_task.id, now=now)
        answer = relay_call(engine, token, opencode_asks())

    assert answer.status_code == 503
    said = answer.json()["error"]["message"]
    assert f"On your {plan} subscription" in said
    assert "a coding job still needs an AI key" in said and "Settings › Language" in said


def test_on_the_own_key_plan_an_anthropic_key_never_bills_esoterias_key_on_responses(
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    claude_key = "sk-ant-api03-own-plan-key"
    fake = FakeProviders(keys={claude_key})
    fake_openai.reply("Should never bill Esoteria.")
    own_model.use_http(fake)
    try:
        model_keys.remember_plan(database, "own-key")
        model_keys.save(database, "anthropic", "claude-sonnet-5-5", SecretStr(claude_key), now=NOW)
        token = coding_job_tokens.mint(
            database, job_id="job-own-plan", task_id=job_task.id, now=NOW
        )
        answer = relay_call(browser, token, opencode_asks())
    finally:
        own_model.use_http(None)

    assert answer.status_code == 503
    assert fake_openai.requests == []
    assert "Anthropic" in answer.json()["error"]["message"]


def test_a_self_hosted_gemini_key_says_gemini_cant_run_coding_jobs_yet(
    monkeypatch: pytest.MonkeyPatch,
    database: sqlite3.Connection,
    job_task: tasks.Task,
) -> None:
    from atlas.api.app import create_app

    for name in ("OPENAI_API_KEY", "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    gemini_key = "AIzaSy-the-users-own-gemini-key"
    fake = FakeProviders(keys={gemini_key})
    own_model.use_http(fake)
    try:
        model_keys.save(database, "gemini", "gemini-3-flash", SecretStr(gemini_key), now=NOW)
        with rep_client(create_app()) as engine:
            now = time.time()
            token = coding_job_tokens.mint(database, job_id="job-gem", task_id=job_task.id, now=now)
            answer = relay_call(engine, token, opencode_asks())
    finally:
        own_model.use_http(None)

    assert answer.status_code == 503
    said = answer.json()["error"]["message"]
    assert "Gemini" in said and "coding jobs" in said
    assert "no AI to run on yet" not in said
