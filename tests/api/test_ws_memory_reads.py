"""What Atlas knows over /ws: memory.overview and memory.files read USER.md (About you, Context),
MEMORY.md (Facts, How you sell, Preferences), the voice file and the memory log, each line with
where it came from."""

import time
from pathlib import Path

from atlas.memory import log, your_voice
from atlas.memory.layout import Line
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.api.memory_calls import call_memory, memory_file, write_entries
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def test_files_read_user_md_as_about_you_and_context_and_memory_md_as_its_three_sections(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(
        isolated_home,
        "USER.md",
        "Dana covers the Nordics.",
        Line("context", "Closing Acme this quarter."),
    )
    write_entries(
        isolated_home,
        "MEMORY.md",
        "Whitfield Freight ships bulk cargo.",
        Line("preferences", "Short replies."),
        "What we sell: Bulk freight lanes from Rotterdam",
        "who buys it: importers' logistics leads",
    )

    files = rpc.call("memory.files")

    assert files["about"]["lines"] == [
        {
            "text": "Dana covers the Nordics.",
            "shown": "Dana covers the Nordics.",
            "source": None,
            "at": None,
        }
    ]
    assert [line["text"] for line in files["context"]] == ["Closing Acme this quarter."]
    assert files["about"]["cap"] == 4_000
    # What the two lines add to the template: "\n  - " and "\n- " before their words.
    assert files["about"]["used"] == 58
    assert [line["text"] for line in files["preferences"]] == ["Short replies."]
    assert files["selling"] == [
        {
            "key": "what_we_sell",
            "value": "Bulk freight lanes from Rotterdam",
            "shown": "Bulk freight lanes from Rotterdam",
        },
        {
            "key": "who_buys",
            "value": "importers' logistics leads",
            "shown": "importers' logistics leads",
        },
    ]
    assert [line["text"] for line in files["business"]["lines"]] == [
        "Whitfield Freight ships bulk cargo."
    ]
    assert files["business"]["rewritten_at"] is None
    assert files["business"]["next_at"] is None
    assert files["learned"] == {"lines": [], "heard": []}
    assert files["voice"] is None or files["voice"]["lines"] == []


def test_overview_groups_the_rep_apart_from_their_world(rpc: Rpc, isolated_home: Path) -> None:
    write_entries(
        isolated_home,
        "USER.md",
        "Dana covers the Nordics.",
        Line("context", "Closing Acme this quarter."),
    )
    write_entries(
        isolated_home,
        "MEMORY.md",
        "Whitfield Freight ships bulk cargo.",
        Line("preferences", "Short replies."),
        "The ask: A 20 minute call",
    )
    your_voice.save("- Writes warm, short emails.\n- Signs off with “Best, Dana”.", at=1_000.0)

    overview = rpc.call("memory.overview")

    assert overview["unavailable"] == []
    assert [(p["group"], p["kind"], p["text"]) for p in overview["points"]] == [
        ("you", "about", "Dana covers the Nordics."),
        ("you", "context", "Closing Acme this quarter."),
        ("you", "preference", "Short replies."),
        ("you", "style", "Writes warm, short emails."),
        ("you", "style", "Signs off with “Best, Dana”."),
        ("remembered", "business", "Whitfield Freight ships bulk cargo."),
        ("remembered", "selling", "The ask: A 20 minute call"),
    ]
    selling = overview["points"][-1]
    assert selling["id"] == "selling:the_ask"
    assert selling["raw"] == "A 20 minute call"
    assert len({p["id"] for p in overview["points"]}) == len(overview["points"])


def test_the_voice_file_reads_line_by_line_with_when_it_was_read(rpc: Rpc) -> None:
    your_voice.save("Opens with “Hi Sam,”.\n\n- Signs off “Best”.", at=1_760_000_000.0)

    voice = rpc.call("memory.files")["voice"]

    assert voice["lines"] == ["Opens with “Hi Sam,”.", "Signs off “Best”."]
    assert voice["read_on"] == "2025-10-09"
    assert voice["read_from"] is None
    assert voice["learned"] == []
    assert voice["said"] == []


def test_the_voices_lines_say_when_they_were_learned_on_both_pages(rpc: Rpc) -> None:
    your_voice.save("Opens with “Hi Sam,”.", at=1_760_000_000.0)

    voice = rpc.call("memory.files")["voice"]
    [point] = rpc.call("memory.overview")["points"]

    assert voice["learned_at"] == 1_760_000_000.0
    assert (point["kind"], point["at"]) == ("style", 1_760_000_000.0)


def test_an_unreadable_file_is_named_and_the_rest_still_reads(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", "Whitfield Freight ships bulk cargo.")
    # A file Atlas can't open at all (here a folder where USER.md should be) is left alone.
    memory_file(isolated_home, "USER.md").unlink(missing_ok=True)
    memory_file(isolated_home, "USER.md").mkdir()

    overview = rpc.call("memory.overview")
    files = rpc.call("memory.files")

    assert overview["unavailable"] == ["About you", "Context"]
    assert [p["kind"] for p in overview["points"]] == ["business"]
    assert files["about"] is None
    assert files["context"] is None
    assert files["preferences"] == []
    assert files["selling"] == []
    assert [line["text"] for line in files["business"]["lines"]] == [
        "Whitfield Freight ships bulk cargo."
    ]


def test_what_a_chat_saved_is_recently_learned_with_the_chat_it_came_from(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Preferences", "fact": "Drafts under 120 words."},
        {"action": "write", "section": "Facts", "fact": "Acme renews in March."},
    )
    rpc.call("session.rename", {"session_id": session, "title": "Acme renewal"})

    files = rpc.call("memory.files")

    learned = files["learned"]["lines"]
    assert [(line["text"], line["file"]) for line in learned] == [
        ("Acme renews in March.", "business"),
        ("Drafts under 120 words.", "preferences"),
    ]
    assert learned[0]["source"] == {
        "kind": "chat",
        "title": "Acme renewal",
        "to": None,
        "channel": None,
        "computer": None,
    }
    assert learned[0]["reader"] is None
    assert learned[0]["at"] >= learned[1]["at"]
    assert [line["said"] for line in learned] == ["Update your memory"] * 2
    business = files["business"]["lines"][0]
    assert business["source"] == {
        "kind": "chat",
        "title": "Acme renewal",
        "to": None,
        "channel": None,
        "computer": None,
    }
    assert business["at"] is not None


def test_what_atlas_itself_dropped_from_your_business_reads_as_atlas_s(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Facts", "fact": "Acme renews in March."},
        {"action": "write", "section": "Facts", "fact": "Globex is a prospect."},
    )
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "forget", "section": "Facts", "fact": "Acme renews in March."},
        {"action": "write", "section": "Facts", "fact": "Acme renews in May."},
        {"action": "forget", "section": "Facts", "fact": "Globex is a prospect."},
    )

    business = rpc.call("memory.files")["business"]

    assert [line["text"] for line in business["lines"]] == ["Acme renews in May."]
    assert [(d["text"], d["why"], d["to"]) for d in business["dropped"]] == [
        ("Globex is a prospect.", "removed", None),
        ("Acme renews in March.", "updated", "Acme renews in May."),
    ]
    learned = rpc.call("memory.files")["learned"]["lines"]
    assert [line["text"] for line in learned][:1] == ["Acme renews in May."]
    assert "Acme renews in March." in [line["text"] for line in learned]
    gone = next(line for line in learned if line["text"] == "Acme renews in March.")
    assert gone["file"] is None


def test_forgetting_everything_forgets_the_memory_log_too(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Facts", "fact": "Acme renews in March."},
    )

    rpc.call("rep.forget")

    files = rpc.call("memory.files")
    assert files["learned"]["lines"] == []
    assert files["business"]["dropped"] == []


def test_the_memory_tool_asks_for_each_fact_in_the_section_the_page_shows_it_in(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(session, "Keep my drafts short from now on")

    memory_tool = next(t for t in fake_openai.requests[-1]["tools"] if t["name"] == "UpdateMemory")
    assert (
        "- Preferences (MEMORY.md): every standing rule for how the user wants you to work"
        in (memory_tool["description"])
    )
    assert memory_tool["parameters"]["properties"]["section"]["enum"] == [
        "Name",
        "What to call them",
        "Timezone",
        "Notes",
        "Context",
        "Facts",
        "How you sell",
        "Preferences",
    ]


def test_a_line_carried_into_the_new_sections_keeps_where_it_came_from(
    rpc: Rpc, isolated_home: Path
) -> None:
    log.append("user", [("add", "Prefers: short replies.", None)], session_id=None, source="told")
    memory_file(isolated_home, "USER.md").parent.mkdir(parents=True, exist_ok=True)
    memory_file(isolated_home, "USER.md").write_text(
        "Dana covers the Nordics.\n§\nPrefers: short replies."
    )

    files = rpc.call("memory.files")

    assert files["preferences"] == [
        {
            "text": "Short replies.",
            "shown": "Short replies.",
            "source": {
                "kind": "told",
                "title": None,
                "to": None,
                "channel": None,
                "computer": None,
            },
            "at": files["preferences"][0]["at"],
        }
    ]
    assert files["preferences"][0]["at"] is not None
    assert [(line["text"], line["file"]) for line in files["learned"]["lines"]] == [
        ("Prefers: short replies.", "preferences")
    ]
    assert [line["text"] for line in files["about"]["lines"]] == ["Dana covers the Nordics."]


def test_what_compose_saved_reads_as_compose_s_as_what_atlas_did_says(rpc: Rpc) -> None:
    with connect() as database:
        create_session(database, "compose-1", source="compose", model="test", now=time.time())
    log.append("user", [("add", "Prefers: bullet points.", None)], session_id="compose-1")

    [learned] = rpc.call("memory.files")["learned"]["lines"]
    detail = [r for r in rpc.call("trail.list", {})["records"] if r["id"].startswith("memory:")]

    assert (learned["source"], learned["reader"]) == (None, "Compose")
    assert detail[0]["detail"] == "From Compose"
