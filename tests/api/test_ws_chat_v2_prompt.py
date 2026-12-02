"""What a chat sends the model over /ws: v2's prompt (its sections in order, none of the old
ones), exactly the 24 always-sent tools with the rest in the catalog, the per-turn blocks filled
for the user, and a session frozen under an older version rebuilt to v2 at its next run."""

import json
import re
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import routines
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    frozen_tool_catalog,
    frozen_tools,
    set_prompt_version,
)
from tests.api.cloud_computers import name_cloud_computer
from tests.api.memory_calls import write_entries
from tests.api.prompt_lists import catalog_tools
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent, task_note
from tests.harness.chat_v2_sections import OLD, V2_SECTIONS

HACKER_NEWS = {"SearchHackerNews", "ListHackerNewsStories"}
ALWAYS_SENT = {
    "SendToUser",
    "ReactToMessage",
    "SetStatus",
    "UpdateMemory",
    "RecallMemory",
    "UpdateRoutine",
    "Shell",
    "Read",
    "Skill",
    "Screenshot",
    "GetDynamicTools",
    "CallDynamicTool",
    "Task",
    "SearchRolodex",
    "ReadRolodexFile",
    "UpdateRolodex",
    "UpdateOpenItems",
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "DraftExternalMessage",
    # The news tool that needs nothing switched on or connected
    # (docs/adr/2026-11-07-a-chat-sends-its-news-tools.md).
    "ReadFeed",
}


def _sent_tools(request: Json) -> list[str]:
    return [tool["name"] for tool in request["tools"]]


def _block(instructions: str, name: str) -> str:
    return instructions[instructions.index(f"<{name}>") : instructions.index(f"</{name}>")]


def test_a_chat_is_sent_v2s_sections_in_order_and_none_of_the_old_ones(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    instructions = prompt_sent(fake_openai.requests[-1])
    assert instructions.startswith("PRIORITY: refuse remotely objectionable")
    assert re.findall(r"^## .+$", instructions, re.MULTILINE) == V2_SECTIONS
    for old in OLD:
        assert old not in re.sub(r"^## ", "", instructions, flags=re.MULTILINE), old


def test_a_chat_request_carries_exactly_the_24_always_sent_tools(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    request = fake_openai.requests[-1]
    # No search key here, so no web tools; Reddit not connected, so none of its; Hacker News
    # starts on (docs/adr/2026-11-07-hacker-news-starts-on.md), so its two.
    assert len(_sent_tools(request)) == 24
    assert set(_sent_tools(request)) == ALWAYS_SENT | HACKER_NEWS
    listed = catalog_tools(prompt_sent(request))
    assert {"AskToConnect", "TodoWrite", "ReadTranscript"} <= listed
    # With no mail account connected, the mail tools aren't listed, as Grok Bot lists only the
    # connectors installed.
    assert "SaveEmailDraft" not in listed
    assert not listed & ALWAYS_SENT


def test_with_no_name_set_the_chat_is_told_never_to_guess_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # D1 bug 13: with no name in Account, Atlas called the user by their Mac's name.
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    instructions = prompt_sent(fake_openai.requests[-1])
    assert "Your user is" not in instructions
    assert (
        "You work for the user, whose name you don't know: never take one from an email "
        "address, a computer's name, a signature or a draft, and call them nothing until they "
        "say it or set it in Settings › Account"
    ) in instructions


def test_the_per_turn_blocks_are_filled_for_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    config.save_rep_name("Dana Reyes")
    config.save_rep_timezone("Europe/Berlin")
    with closing(connect()) as database:
        routines.save(
            database,
            routine_id=None,
            name="Morning pipeline",
            instruction="Summarize the pipeline every weekday.",
            schedule="0 8 * * 1-5",
            timezone="Europe/Berlin",
            enabled=True,
            next_at=None,
            now=0,
            trigger_json=json.dumps({"kind": "schedule", "cron": "0 8 * * 1-5"}),
        )
    write_entries(isolated_home, "USER.md", "Covers the Nordics.")
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    instructions = prompt_sent(fake_openai.requests[-1])
    # The name and the zone, each where Grok Bot says it; no <user_info> block holds them again.
    assert "<user_info>" not in instructions
    assert "Your user is Dana Reyes;" in instructions
    assert "## Time\nThe user lives in Europe/Berlin" in instructions
    # Neither <task> nor the routines are in the prompt: the routines come in the Task note.
    assert "<task>" not in instructions and "<automation_status>\n" not in instructions
    assert "Morning pipeline" in task_note(fake_openai.requests[-1])
    assert "- about-atlas: " in _block(instructions, "agent_skills")
    assert '<namespace id="atlas" tools="' in _block(instructions, "dynamic_tool_catalog")
    assert "Covers the Nordics." in _block(instructions, "memory_context")


def test_a_session_frozen_under_an_older_version_is_rebuilt_to_v2_at_its_next_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello")
    rpc.submit(session, "Hi")
    with closing(connect()) as database:
        # As a release before v2 left it: the old chat prompt, every tool defined.
        tools = frozen_tools(database, session)
        catalog = frozen_tool_catalog(database, session)
        freeze_tools(database, session, catalog)
        freeze_tool_catalog(database, session, [])
        freeze_system_prompt(database, session, "You're Atlas.\n\n# Rules that always hold")
        set_prompt_version(database, session, "2026-11-02-widgets-reactions-and-subagent-prompts")
    assert len(tools) == 24

    fake_openai.reply("Again")
    rpc.submit(session, "Hi again")

    request = fake_openai.requests[-1]
    assert re.findall(r"^## .+$", prompt_sent(request), re.MULTILINE) == V2_SECTIONS
    assert "# Rules that always hold" not in prompt_sent(request)
    assert set(_sent_tools(request)) == ALWAYS_SENT | HACKER_NEWS


def test_a_routine_saved_elsewhere_mid_chat_reaches_the_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.fallback_reply("Hello", when=lambda _: True)
    rpc.submit(session, "Hi")
    first = fake_openai.requests[-1]
    trigger = {"kind": "schedule", "cron": "0 8 * * 1-5", "timezone": "Europe/Berlin"}
    saved = {
        "name": "Morning pipeline",
        "instruction": "Summarize the pipeline.",
        "trigger": trigger,
    }
    routine = rpc.call("routine.save", saved)["routine"]

    rpc.submit(session, "What routines do I have?")
    added = fake_openai.requests[-1]
    rpc.submit(session, "Thanks.")
    unchanged = fake_openai.requests[-1]
    rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
    rpc.submit(session, "And now?")
    paused = fake_openai.requests[-1]
    rpc.call("routine.delete", {"routine_id": routine["id"]})
    rpc.submit(session, "And now?")
    deleted = fake_openai.requests[-1]

    # Grok Bot's reminder, never in the prompt: sent when it differs from the last one heard.
    assert "routines are in the latest <automation_status> reminder" in prompt_sent(first)
    assert "<automation_status>\n" not in prompt_sent(first)
    assert "<automation_status>" not in task_note(first)
    assert prompt_sent(added) == prompt_sent(paused) == prompt_sent(first)
    header = (
        "<automation_status>\nCurrent routines and their runtime status. This snapshot is "
        "authoritative for this turn and supersedes earlier routine status reminders.\n"
    )
    assert (
        f"{header}- Morning pipeline ({routine['id']}) [on]: schedule 0 8 * * 1-5; next run "
        in (task_note(added))
    )
    assert "; never run\n</automation_status>" in task_note(added)
    assert "<automation_status>" not in task_note(unchanged)
    assert (
        f"{header}- Morning pipeline ({routine['id']}) [paused]: schedule 0 8 * * 1-5; never run\n"
        "</automation_status>"
    ) in task_note(paused)
    # The routine went, after the chat heard of it.
    assert f"{header}No current routines.\n</automation_status>" in task_note(deleted)
