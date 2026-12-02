"""The session's Notepad (`notepad/`): pages Atlas writes with `WriteFile` and `EditFile` and reads
back with `read_file` and `SearchFiles` in later runs of the same chat, kept on the server so no
cloud computer is needed or woken (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md)."""

import json
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import frozen_prompts, notepad, published_files
from atlas.store.db import connect
from atlas.tools.untrusted import FROM_THE_NOTEPAD
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD, SUMMARY
from tests.api.test_ws_web import ask
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent, task_note
from tests.fakes.side_calls import is_compression_call

# Files named on MEDIA lines, as a chat without SendToUser names them; a chat that talks
# through SendToUser attaches them instead
# (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


NOW = 1_791_558_000.0


def test_a_later_request_reads_back_a_page_an_earlier_one_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session_id = rpc.call("session.create")["session_id"]

    written = ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/acme.md", "content": "Acme: 3 SDRs\nUses Outreach"},
    )
    read = ask(fake_openai, rpc, session_id, "Read", {"path": "notepad/acme.md"})

    assert written == {
        "path": "notepad/acme.md",
        "created": True,
        "bytes": 26,
        "message": "Made notepad/acme.md (26 bytes).",
    }
    assert read == {
        "path": "notepad/acme.md",
        "content": "1|Acme: 3 SDRs\n2|Uses Outreach",
        "total_lines": 2,
        "message": "Read lines 1–2 of 2 in notepad/acme.md.",
        "untrusted": FROM_THE_NOTEPAD,
    }
    assert fake_cloud_computer.asked() == []


def test_patch_replaces_text_in_a_page_and_answers_the_change(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/acme.md", "content": "Acme: 3 SDRs\nUses Outreach\n"},
    )

    patched = ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {"path": "notepad/acme.md", "old_string": "3 SDRs", "new_string": "4 SDRs"},
    )
    read = ask(fake_openai, rpc, session_id, "Read", {"path": "notepad/acme.md"})

    assert patched == {
        "path": "notepad/acme.md",
        "replaced": 1,
        "diff": (
            "--- notepad/acme.md\n+++ notepad/acme.md\n@@ -1,2 +1,2 @@\n"
            "-Acme: 3 SDRs\n+Acme: 4 SDRs\n Uses Outreach\n"
        ),
        "message": "Replaced 1 place in notepad/acme.md.",
        "untrusted": FROM_THE_NOTEPAD,
    }
    assert read["content"] == "1|Acme: 4 SDRs\n2|Uses Outreach"


def test_patch_says_when_its_text_isnt_in_the_page_or_is_there_more_than_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/leads.md", "content": "Acme: todo\nGlobex: todo"},
    )

    missing = ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {"path": "notepad/leads.md", "old_string": "Initech", "new_string": "x"},
    )
    twice = ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {"path": "notepad/leads.md", "old_string": "todo", "new_string": "done"},
    )
    every = ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {
            "path": "notepad/leads.md",
            "old_string": "todo",
            "new_string": "done",
            "replace_all": True,
        },
    )

    assert missing == {
        "error": "old_string isn't in notepad/leads.md: read it with Read and copy the text"
        " exactly."
    }
    assert twice == {
        "error": "old_string is in notepad/leads.md 2 times (lines 1, 2): give more of the text"
        " around it, or set replace_all."
    }
    assert every["replaced"] == 2


def test_search_files_finds_words_and_pages_in_the_notepad(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/acme.md", "content": "Acme: uses Outreach\nCFO: Dana"},
    )
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/globex.md", "content": "Globex: uses Salesloft"},
    )

    found = ask(
        fake_openai, rpc, session_id, "SearchFiles", {"pattern": "uses", "path": "notepad/"}
    )
    named = ask(
        fake_openai,
        rpc,
        session_id,
        "SearchFiles",
        {"pattern": "glob*", "target": "files", "path": "notepad/"},
    )

    assert found == {
        "pattern": "uses",
        "total": 2,
        "matches": [
            {"path": "notepad/acme.md", "line": 1, "lines": "1:Acme: uses Outreach"},
            {"path": "notepad/globex.md", "line": 1, "lines": "1:Globex: uses Salesloft"},
        ],
        "message": "Found 2 matches in notepad/; showing 1–2.",
        "untrusted": FROM_THE_NOTEPAD,
    }
    assert named["files"] == ["notepad/globex.md"]


def test_credentials_are_never_kept_in_a_page(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/setup.md", "content": "HubSpot api_key=pat-na1-77aa\nOwner: Dana"},
    )
    ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {
            "path": "notepad/setup.md",
            "old_string": "Owner: Dana",
            "new_string": "Owner: Dana, Bearer eyJhbGciOi.payload",
        },
    )

    read = ask(fake_openai, rpc, session_id, "Read", {"path": "notepad/setup.md"})

    assert read["content"] == "1|HubSpot api_key=[REDACTED]\n2|Owner: Dana, Bearer [REDACTED]"


def test_deleting_the_session_deletes_its_pages(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/acme.md", "content": "x"})

    rpc.call("session.delete", {"session_id": session_id})

    with closing(connect()) as database:
        assert notepad.names(database, session_id) == []


def test_writing_a_page_is_not_acting_for_the_rep(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "notepad/acme.md", "content": "Acme: 3 SDRs"}),
        ToolCall("EditFile", {"path": "notepad/acme.md", "old_string": "3", "new_string": "4"}),
    )
    fake_openai.reply("Acme has four SDRs.")

    events = rpc.submit(session_id, "How many SDRs does Acme have?")

    complete = next(event for event in events if event["type"] == "message.complete")
    assert complete["payload"]["acted"] is False


def test_a_page_is_never_published(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/acme.md", "content": "x"})
    fake_openai.reply("Here are my notes.\nMEDIA: notepad/acme.md")
    rpc.submit(session_id, "Send me your notes")

    refused = ask(fake_openai, rpc, session_id, "PublishFile", {"path": "notepad/acme.md"})

    assert refused == {
        "error": "Notepad pages are Atlas's own notes and are never published: write what the user"
        " should have in a file on the cloud computer and publish that."
    }
    with closing(connect()) as database:
        assert published_files.list_files(database, session_id=session_id) == []
    assert fake_cloud_computer.asked() == []


def test_writing_the_notepad_is_offered_up_front_and_older_chats_gain_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi again.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    first = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    with closing(connect()) as database:
        frozen_prompts.set_prompt_version(database, session_id, "an-older-version")
        for freeze, pinned in (
            (frozen_prompts.freeze_tools, frozen_prompts.frozen_tools),
            (frozen_prompts.freeze_tool_catalog, frozen_prompts.frozen_tool_catalog),
        ):
            freeze(
                database,
                session_id,
                [
                    t
                    for t in pinned(database, session_id)
                    if t["name"] not in {"WriteFile", "EditFile"}
                ],
            )

    rpc.submit(session_id, "Hi again")

    assert {"Read", "SearchFiles", "WriteFile", "EditFile"} <= first
    assert {"WriteFile", "EditFile"} <= {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert prompt_sent(fake_openai.requests[-1]) == prompt_sent(fake_openai.requests[0])


def test_each_runs_note_names_the_pages_and_their_sizes_never_their_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/acme.md", "content": "Acme: 3 SDRs\nUses Outreach"},
    )
    fake_openai.reply("Noted.")

    rpc.submit(session_id, "Thanks")

    sent = task_note(fake_openai.requests[-1])

    assert '"notepad_pages": [{"path": "notepad/acme.md", "bytes": 26}]' in sent
    assert "Uses Outreach" not in sent


def test_a_compressed_chat_still_knows_its_pages(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/acme.md", "content": "x"})
    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply("Noted.", usage=PAST_THE_THRESHOLD)
    rpc.submit(session_id, "How is Acme doing?")
    rpc.submit(session_id, "Thanks")
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    assert any(is_compression_call(request) for request in fake_openai.side_requests)
    assert '"notepad_pages": [{"path": "notepad/acme.md", "bytes": 1}]' in task_note(
        fake_openai.requests[-1]
    )


def test_a_write_past_the_notepads_size_is_refused_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  notepad_bytes: 40\n")
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/a.md", "content": "x" * 30})

    written = ask(
        fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/b.md", "content": "y" * 20}
    )
    patched = ask(
        fake_openai,
        rpc,
        session_id,
        "EditFile",
        {"path": "notepad/a.md", "old_string": "x" * 30, "new_string": "z" * 41},
    )
    fake_openai.reply(
        ToolCall("Read", {"path": "notepad/a.md"}),
        ToolCall("WriteFile", {"path": "notepad/a.md", "content": "w" * 40}, call_id="replaced"),
    )
    fake_openai.reply("Done.")
    rpc.submit(session_id, "Rewrite the first page")

    refused = (
        "The Notepad would hold 50 bytes, past its 40-byte limit (it holds 30 now): shorten pages"
        " or merge them with EditFile, then write again."
    )
    assert written == {"error": refused}
    assert patched == {
        "error": "The Notepad would hold 41 bytes, past its 40-byte limit (it holds 30 now):"
        " shorten pages or merge them with EditFile, then write again."
    }
    assert _given(fake_openai, "replaced")["bytes"] == 40


def _given(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """What call `call_id` gave back, from whichever request first carried its output."""
    for request in fake_openai.requests:
        for item in conversation(request):
            if item.get("type") == "function_call_output" and item["call_id"] == call_id:
                given: Json = json.loads(item["output"])
                return given
    raise AssertionError(f"no request carried {call_id}'s output")


def test_a_subagent_reads_and_writes_its_parents_notepad(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    def delegated(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    done = Hold()
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "notepad/plan.md", "content": "Research Acme"}),
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
        ),
    )
    fake_openai.reply("Delegated.")
    fake_openai.reply(
        ToolCall("Read", {"path": "notepad/plan.md"}, call_id="child-read"), when=delegated
    )
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "notepad/acme.md", "content": "Acme: 3 SDRs"}),
        when=delegated,
    )
    fake_openai.reply(done, "Acme researched.", when=delegated)
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Have a helper research Acme")
    done.wait_reached()

    with closing(connect()) as database:
        assert notepad.names(database, session_id) == ["acme", "plan"]
    assert _given(fake_openai, "child-read")["content"] == "1|Research Acme"
    fake_openai.reply("The helper found Acme has 3 SDRs.")
    done.release()
    rpc.events_until_complete(session_id=session_id)
    # The parent's next note names the page the helper wrote, never its words.
    parents = [request for request in fake_openai.requests if not delegated(request)]
    note = task_note(parents[-1])
    assert '"notepad_pages": [{"path": "notepad/acme.md", "bytes": 12}, {"path":' in note
    assert "3 SDRs" not in note


def test_a_page_that_changed_since_the_task_read_it_is_not_written_over(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/acme.md", "content": "v1"})
    meanwhile = Hold()
    fake_openai.reply(ToolCall("Read", {"path": "notepad/acme.md"}))
    fake_openai.reply(
        meanwhile,
        ToolCall("WriteFile", {"path": "notepad/acme.md", "content": "mine"}, call_id="stale"),
    )
    fake_openai.reply(ToolCall("Read", {"path": "notepad/acme.md"}, call_id="reread"))
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "notepad/acme.md", "content": "merged"}, call_id="merged")
    )
    fake_openai.reply("Merged.")

    rpc.call("prompt.submit", {"session_id": session_id, "text": "Update the Acme notes"})
    meanwhile.wait_reached()
    with closing(connect()) as database:
        notepad.write(database, session_id, "acme", "theirs", now=NOW, most_bytes=1_000, expected=1)
    meanwhile.release()
    rpc.events_until_complete()

    assert _given(fake_openai, "stale")["error"] == (
        "Refusing to overwrite notepad/acme.md: it changed since this task last read it."
        " The page was NOT changed. Reload it with Read, merge the change, then call"
        " WriteFile again. For small edits, prefer EditFile so others' changes are kept."
    )
    assert _given(fake_openai, "reread")["content"] == "1|theirs"
    assert _given(fake_openai, "merged")["bytes"] == 6


def test_searching_one_page_searches_only_that_page(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    for name, said in (("acme", "CFO: Dana"), ("acme-research", "CFO: Lee")):
        ask(
            fake_openai,
            rpc,
            session_id,
            "WriteFile",
            {"path": f"notepad/{name}.md", "content": said},
        )

    found = ask(
        fake_openai, rpc, session_id, "SearchFiles", {"pattern": "CFO", "path": "notepad/acme"}
    )

    assert [match["path"] for match in found["matches"]] == ["notepad/acme.md"]


def test_without_a_cloud_computer_every_write_outside_the_notepad_names_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]

    refused = [
        ask(fake_openai, rpc, session_id, "WriteFile", {"path": path, "content": "x"})
        for path in ("acme.md", "saved/leads.txt")
    ]

    only = "Atlas has no cloud computer here, so the only folder it can write in is notepad/."
    assert refused == [{"error": only}, {"error": only}]


def test_a_page_patched_without_a_whole_read_is_still_unread(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(fake_openai, rpc, session_id, "WriteFile", {"path": "notepad/acme.md", "content": "v1"})
    fake_openai.reply(
        ToolCall("EditFile", {"path": "notepad/acme.md", "old_string": "v1", "new_string": "v2"}),
        ToolCall("WriteFile", {"path": "notepad/acme.md", "content": "v3"}, call_id="after"),
    )
    fake_openai.reply("Done.")

    rpc.submit(session_id, "Update the Acme notes")

    assert _given(fake_openai, "after")["error"].startswith(
        "Refusing to overwrite notepad/acme.md: this task hasn't read it."
    )


def test_a_long_line_is_read_in_parts_and_a_part_is_not_a_whole_read(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    ask(
        fake_openai,
        rpc,
        session_id,
        "WriteFile",
        {"path": "notepad/dump.md", "content": "x" * 250_000},
    )
    fake_openai.reply(
        ToolCall("Read", {"path": "notepad/dump.md", "limit": 10}, call_id="part"),
        ToolCall("WriteFile", {"path": "notepad/dump.md", "content": "short"}, call_id="over"),
    )
    fake_openai.reply("Done.")

    rpc.submit(session_id, "Shorten the dump")

    part = _given(fake_openai, "part")
    assert part["total_lines"] == 125
    assert part["next_offset"] == 11
    assert len(part["content"]) < 25_000
    assert "error" in _given(fake_openai, "over")
