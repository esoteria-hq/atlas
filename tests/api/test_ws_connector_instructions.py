"""Connector custom instructions over /ws."""

from contextlib import closing

from atlas.harness import session_context
from atlas.harness.task_context import TASK_CONTEXT_MARKER
from atlas.store import connections, connector_instructions
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.task_waits import wait_for
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent, task_note

SECTION = (
    "## Connector custom instructions\n"
    "Custom instructions are configured for some connected tools (MCP connectors). Always "
    "follow the matching instruction whenever you use that connector's tools, even before your "
    "first call to it:\n"
)
OWNER = "Always set me as the deal owner."
OWNER_LINE = f"- HubSpot: {OWNER}"


def connect_hubspot() -> None:
    with closing(connect()) as database:
        connections.save_connection(
            database,
            provider="hubspot",
            address="rep@acme.com",
            name="Acme",
            scopes=(),
            now=0,
        )


def set_instructions(instructions: str, call_id: str) -> ToolCall:
    arguments = {"server_id": "hubspot", "instructions": instructions}
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": "SetConnectorInstructions", "arguments": arguments},
        call_id=call_id,
    )


def prompt_of(body: dict[str, object]) -> str:
    return str(prompt_sent(body)).split(TASK_CONTEXT_MARKER)[0]


def new_chat_prompt(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    fake_openai.reply("Hello.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")
    return prompt_of(fake_openai.requests[-1])


def test_a_saved_note_holds_from_the_next_turn_and_in_every_chat_after(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    fake_openai.reply(set_instructions(OWNER, "save"))
    fake_openai.reply("Saved.")
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "In HubSpot, always set me as the deal owner")
    rpc.submit(session_id, "Make a deal for Globex")

    later_chat = new_chat_prompt(fake_openai, rpc)

    first, _, next_turn = fake_openai.requests[:3]
    assert tool_output(fake_openai, "save") == {
        "server_id": "hubspot",
        "name": "HubSpot",
        "instructions": OWNER,
    }
    assert "## Connector custom instructions" not in prompt_of(first)
    assert prompt_of(next_turn) == prompt_of(first)
    assert f"{SECTION}{OWNER_LINE}" in task_note(next_turn)
    assert f"{SECTION}{OWNER_LINE}\n\n" in session_context.split(later_chat)[1]
    assert "Connector custom instructions changed" not in task_note(fake_openai.requests[-1])


def test_clearing_a_note_takes_it_out_of_the_section(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    connect_hubspot()
    fake_openai.reply(set_instructions(OWNER, "save"))
    fake_openai.reply("Saved.")
    rpc.submit(rpc.call("session.create")["session_id"], "In HubSpot, set me as the deal owner")
    fake_openai.reply(set_instructions("", "clear"))
    fake_openai.reply("Cleared.")
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Forget that HubSpot rule")
    rpc.submit(session_id, "Make a deal for Globex")

    later_chat = new_chat_prompt(fake_openai, rpc)

    cleared, next_turn = fake_openai.requests[2], fake_openai.requests[4]
    assert tool_output(fake_openai, "clear")["instructions"] is None
    assert f"{SECTION}{OWNER_LINE}" in prompt_of(cleared)
    assert prompt_of(next_turn) == prompt_of(cleared)
    assert (
        "[Connector custom instructions changed since this chat began: none are set now. "
        "Disregard the section in your instructions.]"
    ) in task_note(next_turn)
    assert "Connector custom instructions" not in later_chat


def test_a_run_the_users_words_didnt_start_cant_set_a_note(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    fake_openai.reply(set_instructions(OWNER, "save"))
    fake_openai.reply("Nothing to do.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Deal check",
            "instruction": "Check the deals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "Asia/Kolkata"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for(rpc, task_id, "completed")

    later_chat = new_chat_prompt(fake_openai, rpc)

    assert tool_output(fake_openai, "save")["error"].startswith(
        "Only the user's own words can set a connector's custom instructions"
    )
    assert "Connector custom instructions" not in later_chat


def save_note(instructions: str) -> None:
    with closing(connect()) as database:
        connector_instructions.save(database, "hubspot", instructions, now=0)


def press(fake_openai: FakeOpenAI, rpc: Rpc, instruction: str) -> dict[str, object]:
    fake_openai.reply("Done.")
    screen = {"app": "Google Chrome", "title": "HubSpot", "url": "https://app.hubspot.com"}
    rpc.call("compose.submit", {"instruction": instruction, "screen": screen})
    rpc.events_until_complete()
    return fake_openai.requests[-1]


def test_a_compose_press_follows_a_note_saved_before_its_session_began(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    save_note(OWNER)

    pressed = press(fake_openai, rpc, "Make a deal for Globex")

    assert f"{SECTION}{OWNER_LINE}\n\n" in prompt_of(pressed)
    assert "Connector custom instructions changed" not in task_note(pressed)


def test_a_compose_press_follows_a_note_saved_since_its_session_began(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    before = press(fake_openai, rpc, "Make a deal for Globex")
    save_note(OWNER)

    since = press(fake_openai, rpc, "Make a deal for Initech")

    assert "## Connector custom instructions" not in prompt_of(before)
    assert prompt_of(since) == prompt_of(before)
    assert f"{SECTION}{OWNER_LINE}" in task_note(since)


def test_a_note_saved_then_cleared_mid_chat_is_said_cleared(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    fake_openai.fallback_reply("Done.", when=lambda _: True)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    save_note(OWNER)
    rpc.submit(session_id, "Make a deal for Globex")
    saved = fake_openai.requests[-1]
    save_note("")
    rpc.submit(session_id, "Make a deal for Initech")
    cleared = fake_openai.requests[-1]

    assert f"{SECTION}{OWNER_LINE}" in task_note(saved)
    assert (
        "[Connector custom instructions changed since this chat began: none are set now. "
        "Disregard the section in your instructions.]"
    ) in task_note(cleared)


def test_a_note_cleared_mid_chat_from_two_is_said_changed_though_the_rest_reads_the_same(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_hubspot()
    with closing(connect()) as database:
        connections.save_connection(
            database, provider="pipedrive", address="rep@acme.com", name="Acme", scopes=(), now=1
        )
        connector_instructions.save(database, "pipedrive", "Log every call as an activity.", now=0)
    save_note(OWNER)
    fake_openai.fallback_reply("Done.", when=lambda _: True)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    began = prompt_of(fake_openai.requests[-1])
    with closing(connect()) as database:
        connector_instructions.save(database, "pipedrive", "", now=0)
    rpc.submit(session_id, "Make a deal for Globex")

    assert f"{SECTION}{OWNER_LINE}\n- Pipedrive: Log every call as an activity." in began
    assert (
        "[Connector custom instructions changed since this chat began; this replaces the section"
        f" in your instructions.]\n{SECTION}{OWNER_LINE}"
    ) in task_note(fake_openai.requests[-1])


def test_a_routine_run_follows_the_users_connector_notes(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    connect_hubspot()
    save_note(OWNER)
    fake_openai.reply("Nothing new.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Deal check",
            "instruction": "Check the deals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "Asia/Kolkata"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for(rpc, task_id, "completed")

    run = next(body for body in fake_openai.requests if "## Routine run" in prompt_sent(body))
    assert f"{SECTION}{OWNER_LINE}" in prompt_of(run)
