"""Each Subagent type runs on the model models.yaml names for it (`llm.subagents`), the rest on
the profile's own model."""

import time

import pytest
import yaml

from atlas import config, paths
from atlas.store import runs
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.suite_fixtures import SUITE_MODEL
from tests.waits import HANG_GUARD


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def test_a_subagent_type_runs_on_its_own_model_and_the_rest_on_the_profiles(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    settings = yaml.safe_load(paths.models_file().read_text())
    settings["llm"]["subagents"] = {"executor": "gpt-5.6-luna"}
    paths.models_file().write_text(yaml.safe_dump(settings))
    for subagent_type in ("executor", "knowledgeWork"):
        fake_openai.reply(
            ToolCall(
                "Task",
                {
                    "subagent_type": subagent_type,
                    "description": "Acme",
                    "prompt": "Find Acme's renewal date.",
                },
            ),
            when=lambda body: not _child(body) and not is_side_call(body),
        )
    fake_openai.fallback_reply("Done.", when=lambda body: not is_side_call(body))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "When does Acme renew?")
    deadline = time.monotonic() + HANG_GUARD
    while not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    models = {
        prompt_sent(body).split("\n", 1)[0]: body["model"]
        for body in fake_openai.requests
        if _child(body)
    }
    assert models == {
        "You are Atlas running as the executor Subagent.": "gpt-5.6-luna",
        "You are Atlas running as the knowledgeWork Subagent.": SUITE_MODEL,
    }
    parent = next(b for b in fake_openai.requests if not _child(b) and not is_side_call(b))
    assert parent["model"] == SUITE_MODEL
    database = connect()
    recorded = {
        task["description"] + " " + (task["subagent_type"] or ""): run.model
        for task in rpc.call("task.list")["tasks"]
        if task["parent_id"]
        for run in runs.of_task(database, task["id"])
    }
    assert recorded == {"Acme executor": "gpt-5.6-luna", "Acme knowledgeWork": SUITE_MODEL}


def test_a_type_whose_models_key_is_not_set_runs_on_the_profiles_model(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(config.API_KEYS["kimi"], raising=False)
    settings = yaml.safe_load(paths.models_file().read_text())
    settings["llm"]["subagents"] = {"executor": "kimi-k3.1-pro"}
    paths.models_file().write_text(yaml.safe_dump(settings))
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Acme", "prompt": "Find Acme's date."},
        ),
        when=lambda body: not _child(body) and not is_side_call(body),
    )
    fake_openai.fallback_reply("Done.", when=lambda body: not is_side_call(body))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "When does Acme renew?")
    deadline = time.monotonic() + HANG_GUARD
    while not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    assert {body["model"] for body in fake_openai.requests if _child(body)} == {SUITE_MODEL}
