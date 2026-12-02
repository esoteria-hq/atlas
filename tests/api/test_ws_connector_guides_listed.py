"""A connector guide is listed once its app is connected: with nothing connected the prompt lists
none, using-connected-apps comes with any app and using-custom-mcp with a custom MCP server; a
connect or disconnect mid-chat comes through the skills-changed note with the frozen prompt as it
was, and the next summary's rebuilt prompt lists what is connected then. Rounds follow the same
rule, and an unlisted guide still loads by name."""

from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.store.connections import delete_connection, save_connection
from atlas.store.db import connect
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Rpc
from tests.api.test_rounds import ROUNDS, at, wait_until
from tests.api.test_ws_compression import SUMMARY, long_session
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent, task_note
from tests.fakes.side_calls import is_compression_call

# Listed beside every connected app's own guide.
ANY_APP = {"using-connected-apps"}
SKILLS_CHANGED = "Skills changed since this chat began"


def _guides(instructions: str) -> set[str]:
    """The connector guides the prompt lists."""
    return {name for name in skill_names(skill_list(instructions)) if name.startswith("using-")}


def _connect(provider: str) -> str:
    with closing(connect()) as database:
        connection = save_connection(
            database, provider=provider, address="maya@acme.com", name="", scopes=(), now=1.0
        )
        database.commit()
    return connection.id


def _disconnect(connection_id: str) -> None:
    with closing(connect()) as database:
        delete_connection(database, connection_id)
        database.commit()


def test_with_nothing_connected_no_connector_guide_is_listed(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Prepare a proposal")

    assert _guides(prompt_sent(fake_openai.requests[-1])) == set()


def test_a_custom_mcp_server_brings_its_guide_and_the_connected_apps_guide(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _connect("custom_mcp")
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Prepare a proposal")

    assert _guides(prompt_sent(fake_openai.requests[-1])) == ANY_APP | {"using-custom-mcp"}


def test_an_unlisted_guide_still_loads_by_name(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "using-hubspot"}).result

    assert loaded["name"] == "using-hubspot"
    assert loaded["content"]


def test_connecting_hubspot_mid_chat_names_its_guide_in_the_note_and_leaves_the_prompt(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare a proposal")
    frozen = prompt_sent(fake_openai.requests[-1])
    assert SKILLS_CHANGED not in task_note(fake_openai.requests[-1])

    _connect("hubspot")
    fake_openai.reply("Updated.")
    rpc.submit(session, "Now use HubSpot")

    note = task_note(fake_openai.requests[-1]).split(SKILLS_CHANGED, 1)[1]
    added = [line for line in note.splitlines() if line.startswith("- ")]
    # HubSpot is reached through the shared app tools, so their guide comes with it.
    assert [line.split(":", 1)[0] for line in added] == [
        "- using-connected-apps",
        "- using-hubspot",
        "- using-sales-apis",
    ]
    assert added[1] == (
        "- using-hubspot: When the user wants HubSpot work beyond one quick lookup: updating"
        " contacts, companies or deals, moving deals through stages, finding duplicates, lists,"
        " imports or exports, logging notes, tasks or meetings, sequences, or sending email,"
        " read this before your first HubSpot step."
    )
    assert prompt_sent(fake_openai.requests[-1]) == frozen


def test_disconnecting_mid_chat_says_the_guide_is_no_longer_available(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    hubspot = _connect("hubspot")
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare a proposal")
    frozen = prompt_sent(fake_openai.requests[-1])
    assert _guides(frozen) == ANY_APP | {"using-hubspot", "using-sales-apis"}

    _disconnect(hubspot)
    fake_openai.reply("Noted.")
    rpc.submit(session, "I disconnected HubSpot")

    note = task_note(fake_openai.requests[-1])
    assert "No longer available: using-connected-apps, using-hubspot, using-sales-apis" in note
    assert prompt_sent(fake_openai.requests[-1]) == frozen


def test_after_a_summary_the_rebuilt_prompt_lists_the_guide_connected_mid_chat(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = long_session(fake_openai, rpc)
    assert "using-hubspot" not in _guides(prompt_sent(fake_openai.requests[-1]))

    _connect("hubspot")
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    rpc.submit(session, "And Globex?")

    assert "using-hubspot" in _guides(prompt_sent(fake_openai.requests[-1]))
    assert SKILLS_CHANGED not in task_note(fake_openai.requests[-1])


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.mark.parametrize("app_options", [{"run_briefs": False, "own_work": {"rounds", "tidy_up"}}])
def test_a_round_lists_only_the_connected_apps_guides(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, app_options: dict[str, Any]
) -> None:
    config.save_rep_timezone("UTC")
    _connect("hubspot")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(12)
    wait_until(lambda: any(ROUNDS in prompt_sent(r) for r in fake_openai.requests))

    round_prompt = next(prompt_sent(r) for r in fake_openai.requests if ROUNDS in prompt_sent(r))
    assert "using-hubspot" in _guides(round_prompt)
    assert "using-salesforce" not in _guides(round_prompt)
