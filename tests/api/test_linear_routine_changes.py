"""Linear's words are never the user's, as in Grok Bot, whose event wakes never carry its trusted
routine marker: a routine's run a Linear delivery started and a Wake-up Linear's news started
count as woken by someone else's message, so each routine change they make waits on its Allow or
Deny card (.scratch/coding-agents/issues/12-github-routines-and-babysit-this-pull-request.md)."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.tokens import write_private
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ROUTE, TEAM, body, post, setup
from tests.api.test_outside_woken_routine_changes import decided, held_change, listed
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def enabled(rpc: Rpc, routine: Json) -> bool:
    found = listed(rpc, routine["id"])
    assert found is not None
    return found["enabled"]


def test_a_run_linear_started_changes_its_routine_only_once_the_user_allows_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    routine = setup(rpc, browser, isolated_home)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("The issue says to stop watching; pausing waits for you.")

    assert post(browser, body()).status_code == 200

    card = held_change(rpc)
    assert card["yes_word"] == "Allow"
    assert enabled(rpc, routine) is True

    decided(rpc, card, "approve")

    assert enabled(rpc, routine) is False


def test_a_wake_up_linears_news_started_changes_a_routine_only_once_the_user_allows_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    routine = setup(rpc, browser, isolated_home)
    binding: dict[str, Any] = {
        "connection_id": rpc.call("connection.list")["connections"][-1]["id"],
        "routine_id": "",
        "revision": 1,
        "team_id": TEAM,
        "actions": ["update"],
        "secret": "webhook-secret-long",
        "ambient": True,
    }
    write_private(paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"), binding)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("The issue asks to stop the review routine; pausing waits for you.")

    assert post(browser, body()).status_code == 200

    card = held_change(rpc)
    assert enabled(rpc, routine) is True

    decided(rpc, card, "approve")

    assert enabled(rpc, routine) is False
