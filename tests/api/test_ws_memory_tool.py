"""UpdateMemory over /ws: one fact a call, written to or forgotten from its section of USER.md or
MEMORY.md; a correction is a forget, then a write. A line takes its words and the bullet before
it ("\n- ", or "\n  - " under Notes) from its file's 4,000 characters. The old `memory` tool's
calls are refused with what to call instead."""

from pathlib import Path

import pytest

from tests.api.atlas_card_results import settled
from tests.api.memory_calls import call_memory, entries_on_disk, text_on_disk, write_entries
from tests.api.rpc import Rpc
from tests.api.task_waits import wait_for
from tests.api.test_atlas_card_contract import routine_run
from tests.api.tool_results import tools_own
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

SAVED = "Write saved. This update is complete — do not repeat it."


@pytest.fixture
def session_id(rpc: Rpc) -> str:
    return rpc.call("session.create")["session_id"]


def test_the_model_is_offered_update_memory_and_recall_memory_in_grok_bots_shape(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str
) -> None:
    fake_openai.reply("Hello")
    rpc.submit(session_id, "Hi")

    tools = {tool["name"]: tool for tool in fake_openai.requests[0]["tools"]}
    update, recall = tools["UpdateMemory"], tools["RecallMemory"]
    assert "memory" not in tools
    assert (update["type"], update["strict"]) == ("function", False)
    assert (
        "write saves a fact (deduped); forget drops one line by its text, or a part of it no "
        "other line holds (quotes and dashes may differ; find it with RecallMemory), so pair it "
        "with a write to correct a fact. Save without asking and mention it in passing."
    ) in update["description"]
    assert update["parameters"]["required"] == ["action", "fact", "section"]
    assert update["parameters"]["properties"]["action"]["enum"] == ["write", "forget"]
    assert update["parameters"]["properties"]["section"]["enum"] == [
        "Name",
        "What to call them",
        "Timezone",
        "Notes",
        "Context",
        "Facts",
        "How you sell",
        "Preferences",
    ]
    assert "the rep" not in update["description"]
    assert "Memory is not files on the cloud computer" in recall["description"]
    assert recall["parameters"]["required"] == ["query"]
    limit = recall["parameters"]["properties"]["limit"]
    assert (limit["minimum"], limit["maximum"]) == (1, 50)


def test_a_write_saves_the_fact_in_its_section_and_reports_usage_but_not_the_entries(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    [result] = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "write", "section": "Notes", "fact": "  Covers the Nordics.  "},
    )

    assert result == {
        "success": True,
        "done": True,
        "target": "user",
        "usage": "0% — 24/4,000 chars",
        "entry_count": 1,
        "message": "Entry added.",
        "note": SAVED,
    }
    assert entries_on_disk(isolated_home, "USER.md") == ["Covers the Nordics."]


def test_facts_are_lines_of_the_section_named_and_an_existing_one_is_not_added_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    first, second, again, context = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "write", "section": "Facts", "fact": "Sells Atlas Cloud."},
        {"action": "write", "section": "Facts", "fact": "Acme renews in March."},
        {"action": "write", "section": "Facts", "fact": "Sells Atlas Cloud."},
        {"action": "write", "section": "Context", "fact": "Hiring a rep."},
    )

    assert text_on_disk(isolated_home, "MEMORY.md").endswith(
        "## Facts\n- Sells Atlas Cloud.\n- Acme renews in March.\n## How you sell\n## Preferences\n"
    )
    assert [first["message"], second["message"]] == ["Entry added.", "Entry added."]
    assert again["message"] == "Entry already exists (no duplicate added)."
    assert again["entry_count"] == 2
    assert context["target"] == "user"
    assert "## Context\n_What they care about" in text_on_disk(isolated_home, "USER.md")
    assert text_on_disk(isolated_home, "USER.md").endswith("- Hiring a rep.\n")


def test_a_write_past_the_cap_moves_the_oldest_line_to_archived_memory_and_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    long_entry = "n" * 3_985
    write_entries(isolated_home, "USER.md", long_entry)

    [result] = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "write", "section": "Notes", "fact": "Covers the Nordics."},
    )

    assert result["success"] is True
    assert result["archived"] == [long_entry]
    assert "still found by RecallMemory" in result["archived_note"]
    assert entries_on_disk(isolated_home, "USER.md") == ["Covers the Nordics."]


def test_a_fact_too_long_to_fit_alone_is_refused_and_nothing_changes(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    fact = "Territory: " + "n" * 3_984
    saved, refused = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "write", "section": "Notes", "fact": fact},
        {"action": "write", "section": "Notes", "fact": fact + "x"},
    )

    assert saved["success"] is True
    assert saved["usage"] == "100% — 4,000/4,000 chars"
    assert refused["success"] is False
    assert refused["error"].endswith("Shorten the entry, then retry.")
    assert entries_on_disk(isolated_home, "USER.md") == [fact]


def test_forget_drops_the_fact_its_exact_recorded_text_names(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", "Acme", "Acme renews in March.")

    [result] = call_memory(
        fake_openai, rpc, session_id, {"action": "forget", "section": "Facts", "fact": "Acme"}
    )

    assert result["message"] == "Entry removed."
    assert result["removed_entry"] == "Acme"
    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Acme renews in March."]


def test_a_correction_is_a_forget_then_a_write(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    write_entries(isolated_home, "USER.md", "Lives in Delhi.", "Covers the Nordics and Baltics.")

    forgot, wrote = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "forget", "section": "Notes", "fact": "Covers the Nordics and Baltics."},
        {"action": "write", "section": "Notes", "fact": "Covers the Nordics only."},
    )

    assert (forgot["message"], wrote["message"]) == ("Entry removed.", "Entry added.")
    assert entries_on_disk(isolated_home, "USER.md") == [
        "Lives in Delhi.",
        "Covers the Nordics only.",
    ]


def test_forget_matches_a_fact_retyped_with_straight_quotes_hyphens_and_new_spacing(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    stored = "Dana’s quota — $1.2M   “net new” this year."
    write_entries(isolated_home, "USER.md", stored)

    [result] = call_memory(
        fake_openai,
        rpc,
        session_id,
        {
            "action": "forget",
            "section": "Notes",
            "fact": 'Dana\'s quota - $1.2M "net new" this year.',
        },
    )

    assert result["removed_entry"] == stored
    assert entries_on_disk(isolated_home, "USER.md") == []


def test_forgetting_what_matches_several_facts_or_none_changes_nothing_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", "Acme renews in March.", "Globex renews in May.")

    several, none = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"action": "forget", "section": "Facts", "fact": "renews"},
        {"action": "forget", "section": "Facts", "fact": "Acme renewal date"},
    )

    assert several == {
        "success": False,
        "error": "Multiple entries matched 'renews'. Be more specific.",
        "matches": ["Acme renews in March.", "Globex renews in May."],
    }
    assert none == {
        "success": False,
        "error": (
            "No entry matched 'Acme renewal date'. Retry the forget with the text copied "
            "verbatim from the intended entry (closest_entries below)."
        ),
        "closest_entries": ["Acme renews in March."],
        "current_entries": ["Acme renews in March.", "Globex renews in May."],
    }
    assert entries_on_disk(isolated_home, "MEMORY.md") == [
        "Acme renews in March.",
        "Globex renews in May.",
    ]


def test_the_users_word_in_their_discussion_of_a_card_saves_what_to_call_them(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    fake_openai.reply("Nothing new.")
    task_id = routine_run(rpc)
    assert settled(rpc, task_id)["task"]["status"] == "completed"
    call_me = {"action": "write", "section": "What to call them", "fact": "Dana"}
    fake_openai.reply(ToolCall("UpdateMemory", {**call_me, "users_word": "call me Dana"}))
    fake_openai.reply("Will do, Dana.")

    asked = rpc.call("execution.ask", {"task_id": task_id, "text": "By the way, call me Dana."})
    wait_for(rpc, asked["task_id"], "completed")

    [saved] = [
        tools_own(item)
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert saved["success"] is True
    assert entries_on_disk(isolated_home, "USER.md") == ["What to call them: Dana"]


def test_malformed_calls_say_what_to_send_and_change_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    results = call_memory(
        fake_openai,
        rpc,
        session_id,
        {"section": "Notes", "fact": "Covers the Nordics."},
        {"action": "append", "section": "Notes", "fact": "Covers the Nordics."},
        {"action": "write", "section": "Team", "fact": "Covers the Nordics."},
        {"action": "write", "section": "Notes", "fact": "  "},
        {"action": "write", "section": "Notes", "fact": "Prefers: short replies."},
    )

    assert [result["error"] for result in results] == [
        "'action' must be 'write' or 'forget'.",
        "'action' must be 'write' or 'forget' (got 'append').",
        "'section' must be one of: Name, What to call them, Timezone, Notes, Context, Facts, How "
        "you sell, Preferences.",
        "'fact' is required for 'write'.",
        "The 'Prefers:' label is retired: save the rule in section 'Preferences', in its own "
        "words without the label.",
    ]
    assert all(result["success"] is False for result in results)
    assert entries_on_disk(isolated_home, "USER.md") == []


def test_a_call_to_the_old_memory_tool_is_refused_with_what_to_call_instead(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    fake_openai.reply(
        ToolCall("memory", {"action": "add", "target": "user", "content": "Covers the Nordics."}),
        ToolCall(
            "memory",
            {"target": "memory", "operations": [{"action": "add", "content": "Sells Atlas."}]},
        ),
    )
    fake_openai.reply("Done.")

    rpc.submit(session_id, "Remember that I cover the Nordics")

    outputs = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert len(outputs) == 2
    for output in outputs:
        assert "The memory tool is now UpdateMemory" in output
        assert "correct a fact with a forget, then a write" in output
    assert entries_on_disk(isolated_home, "USER.md") == []
    assert entries_on_disk(isolated_home, "MEMORY.md") == []
