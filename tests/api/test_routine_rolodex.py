"""A routine that reads the Rolodex needs nothing connected: the Rolodex is Atlas's own, so reading
a routine sentence and the chat's routine list (the `routine` tool's get) both tell the model it is
there, read with the Rolodex page tools, and such a routine is saved with no account, even before
any reading fills the Rolodex."""

import json

from atlas.harness import routine_reading
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.fakes.side_calls import routine_reading_reply

SENTENCE = "Every Monday, list deals that went quiet in my Rolodex"
ROLODEX_TOOLS = [
    "ReadRolodexIndex",
    "ListRolodexLinks",
    "ReadRolodexFile",
    "FindRolodexRoutes",
    "SearchRolodex",
]


def _rolodex(sources: list[Json]) -> Json:
    [rolodex] = [source for source in sources if source["name"] == "Rolodex"]
    return rolodex


def test_reading_a_routine_tells_the_model_the_rolodex_needs_no_connection(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        routine_reading_reply(
            name="Quiet deals",
            description="Deals that went quiet, every Monday",
            task="List deals that went quiet in my Rolodex",
            schedule="0 9 * * 1",
            schedule_said="Every Monday at 9 am",
        ),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )

    read = rpc.call("routine.read", {"sentence": SENTENCE})

    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert asked["connections"] == []
    rolodex = _rolodex(asked["built_in_sources"])
    assert sorted(rolodex["tools"]) == sorted(ROLODEX_TOOLS)
    assert "no connection" in prompt_sent(fake_openai.side_requests[-1])
    assert read["problem"] is None


def test_the_chats_routine_list_offers_the_rolodex_as_built_in(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    listed = run_tool(fake_openai, rpc, "routine", {"action": "get"}).result

    assert listed["connected_accounts"] == []
    assert sorted(_rolodex(listed["built_in_sources"])["tools"]) == sorted(ROLODEX_TOOLS)


def test_a_rolodex_routine_is_saved_with_nothing_connected(rpc: Rpc) -> None:
    saved = rpc.call(
        "routine.save",
        {
            "name": "Quiet deals",
            "instruction": "List deals that went quiet in my Rolodex",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    assert saved["name"] == "Quiet deals"
    assert [routine["id"] for routine in rpc.call("routine.list")["routines"]] == [saved["id"]]
