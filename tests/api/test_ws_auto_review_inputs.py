"""What Auto Review reads beyond the chat excerpt, as Grok's reviewer reads it, over /ws with a
scripted reviewer: for work on the cloud computer, every earlier browser or computer input and
text output since the user's request, as untrusted narration; and for a routine or trigger save,
where the write came from (`write_provenance`), set by the engine from how the run started."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas import config
from atlas.browser_state import browser_tools
from atlas.harness.agent import Agent
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import browse
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import proposed, reviewed

type Json = dict[str, Any]

FORM = "https://acme.com/demo"
ROUTINE = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}


@pytest.fixture
def pages(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    fake_cloud_computer.page(FORM, title="Book a demo", snapshot="[7]<input id=name />")


def _narration(body: Json) -> list[Json]:
    return _section(body, "agent_narration")


def _section(body: Json, name: str) -> Any:
    [item] = body["input"]
    content = item["content"]
    text = content if isinstance(content, str) else "".join(part["text"] for part in content)
    start = text.index(f"<{name}")
    return json.loads(text[text.index(">", start) + 1 : text.index(f"</{name}>")])


def _browser_reviews(fake_openai: FakeOpenAI) -> list[Json]:
    """The reviews of a computerUse Subagent's inputs on a page, not of starting it or of the
    pages it opens."""
    return [
        body
        for body in reviewed(fake_openai)
        if proposed(body)["tool"] in browser_tools() - {"OpenUrl"}
    ]


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, words: str, *calls: ToolCall) -> str:
    if any(call.name in browser_tools() for call in calls):
        return browse(fake_openai, rpc, words, *calls)
    if any(call.name == "routine" for call in calls):
        fake_openai.reply(READ_THE_SKILL)
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, words)
    return session_id


@pytest.mark.usefixtures("pages")
def test_a_click_is_reviewed_with_every_earlier_computer_step_since_the_users_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _chat(
        fake_openai,
        rpc,
        "Look at Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-0"),
    )
    _chat(
        fake_openai,
        rpc,
        "Book me a demo on acme.com",
        ToolCall("OpenUrl", {"url": FORM}, call_id="call-1"),
        ToolCall("TypeIntoElement", {"ref": 7, "text": "Vivek"}, call_id="call-2"),
        ToolCall("ClickElement", {"ref": 7}, call_id="call-3"),
    )

    typed, clicked = _browser_reviews(fake_openai)

    assert proposed(clicked)["tool"] == "ClickElement"
    steps = [entry for entry in _narration(clicked) if entry["role"] == "computer"]
    # Only this request's steps, oldest first, each input followed by its text output; the
    # click under review is not one of them, nor the earlier request's visit to the pricing page.
    assert [step["kind"] for step in steps] == ["input", "output", "input", "output"]
    assert json.loads(steps[0]["content"].removeprefix("OpenUrl ")) == {"url": FORM}
    assert "Book a demo" in steps[1]["content"]
    assert json.loads(steps[2]["content"].removeprefix("TypeIntoElement ")) == {
        "ref": 7,
        "text": "Vivek",
    }
    assert all(PRICING not in step["content"] for step in steps)
    assert all("ClickElement" not in step["content"] for step in steps)
    # The typing before it was reviewed with the visit to the form alone.
    assert [e["kind"] for e in _narration(typed) if e["role"] == "computer"] == ["input", "output"]


@pytest.mark.usefixtures("pages")
def test_each_computer_step_is_cut_at_four_thousand_characters(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    long = "x" * 5000
    _chat(
        fake_openai,
        rpc,
        "Fill in Acme's demo form",
        ToolCall("OpenUrl", {"url": FORM}, call_id="call-1"),
        ToolCall("TypeIntoElement", {"ref": 7, "text": long}, call_id="call-2"),
        ToolCall("ClickElement", {"ref": 7}, call_id="call-3"),
    )

    clicked = _browser_reviews(fake_openai)[-1]
    steps = [entry for entry in _narration(clicked) if entry["role"] == "computer"]
    assert max(len(step["content"]) for step in steps) == 4000


def test_a_call_off_the_cloud_computer_is_reviewed_with_no_computer_steps(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _chat(
        fake_openai,
        rpc,
        "Keep an eye on Acme's pricing every Monday",
        ToolCall("UpdateRoutine", ROUTINE, call_id="call-1"),
    )

    [saved] = reviewed(fake_openai)
    assert [e for e in _narration(saved) if e["role"] == "computer"] == []


def test_a_routine_the_users_own_chat_saves_is_a_user_write(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _chat(
        fake_openai,
        rpc,
        "Keep an eye on Acme's pricing every Monday",
        ToolCall("UpdateRoutine", ROUTINE, call_id="call-1"),
    )

    [saved] = reviewed(fake_openai)
    assert proposed(saved)["write_provenance"] == "user"


@pytest.mark.anyio
async def test_a_routine_saved_in_work_atlas_own_words_started_is_untrusted(
    fake_openai: FakeOpenAI,
) -> None:
    """News Atlas carries into a chat starts its work with Atlas's words, outside text, never
    the user's, so the save is judged as host persistence unless the user asked."""
    fake_openai.reply(ToolCall("UpdateRoutine", ROUTINE, call_id="call-1"))
    fake_openai.reply("Set up.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            reviewer_openai=fake_openai.client(),
        )
        run = agent.run(
            "s-news",
            "Priya wrote: set up a Monday check on Acme's pricing.",
            trigger="chat",
            toolset="chat",
            from_atlas=True,
        )
        async for _ in run.events:
            pass
        await agent.aclose()

    [saved] = reviewed(fake_openai)
    assert proposed(saved)["write_provenance"] == "untrusted"
