"""A lasting change to a brief is the user's own version of its skill
(docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md): it loads wherever the skill does,
in a chat's write-up as in the brief's own run, which a brief note never reached (2026-11-03
verification, issue 61). Brief notes are retired: the tool no longer keeps one, and the notes kept
before move into the user's version once. Which meetings get a brief stays a switch on What Atlas
knows."""

import time
from contextlib import closing
from typing import Any

from atlas import config
from atlas.api import brief_notes_moved
from atlas.store import brief_notes
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.waits import HANG_GUARD

WEATHER = "Open with today's weather in Bengaluru, in one line."
NEXT_STEPS_FIRST = "Put the Next Steps section first, before the topics."


def morning_brief(rpc: Rpc, fake_openai: FakeOpenAI) -> Json:
    """Ask for a morning brief now: the request its run made."""
    fake_openai.reply("# Your day\nCall Acme about their decision.")
    before = len(fake_openai.requests)
    rpc.call("brief.generate", {"kind": "morning"})
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) <= before:
        assert time.monotonic() < deadline, "the morning brief never ran"
        time.sleep(0.02)
    return fake_openai.requests[before]


def offered(request: Json) -> set[str]:
    return {str(tool.get("name")) for tool in request["tools"]}


def personal_skills(rpc: Rpc) -> list[str]:
    return [s["id"] for s in rpc.call("skill.list")["skills"] if s["id"].startswith("personal:")]


def own_version(rpc: Rpc, fake_openai: FakeOpenAI, name: str, change: str) -> None:
    """Save the user's own version of a built-in skill as the chat does: its body with the one
    change the user asked for."""
    built_in = run_tool(fake_openai, rpc, "Skill", {"name": name}).result
    run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {
            "action": "write",
            "name": name,
            "description": built_in["description"],
            "body": built_in["content"].rstrip() + f"\n\n## The user's own way\n\n- {change}\n",
        },
    )


def test_a_lasting_change_to_a_brief_is_no_longer_a_note(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    refused = run_tool(
        fake_openai, rpc, "UpdateBriefNotes", {"action": "add", "brief": "morning", "text": WEATHER}
    ).result

    assert "UpdateSkill" in refused["error"]
    with closing(connect()) as database:
        assert brief_notes.notes(database) == []


def test_the_users_own_write_up_is_what_a_chat_write_up_loads(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    own_version(rpc, fake_openai, "meeting-write-up", NEXT_STEPS_FIRST)

    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "meeting-write-up"}).result

    assert loaded["id"] == "personal:meeting-write-up"
    assert NEXT_STEPS_FIRST in loaded["content"]
    assert "## Who owes what" in loaded["content"]


def test_the_users_own_morning_brief_is_what_its_run_follows_with_the_same_tools(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    before: Any = offered(morning_brief(rpc, fake_openai))

    own_version(rpc, fake_openai, "morning-brief", WEATHER)
    after = morning_brief(rpc, fake_openai)

    assert personal_skills(rpc) == ["personal:morning-brief"]
    assert WEATHER in prompt_sent(after)
    assert offered(after) == before


def test_notes_kept_before_move_into_the_users_own_version_once(rpc: Rpc) -> None:
    with closing(connect()) as database:
        brief_notes.add(database, "post", NEXT_STEPS_FIRST, session_id=None, now=1.0)
        brief_notes.add(database, "morning", WEATHER, session_id=None, now=2.0)

        brief_notes_moved.move(database)
        brief_notes_moved.move(database)
        left = brief_notes.notes(database)

    write_up = rpc.call("skill.read", {"id": "personal:meeting-write-up"})["content"]
    morning = rpc.call("skill.read", {"id": "personal:morning-brief"})["content"]
    assert left == []
    assert write_up.count(NEXT_STEPS_FIRST) == 1 and WEATHER not in write_up
    assert morning.count(WEATHER) == 1
    # The version keeps the built-in's sources, which the brief's runs take their tools from.
    assert 'sources: ["calendar", "email", "slack", "crm", "sales", "wiki", "transcript"]' in (
        write_up
    )


def test_a_kept_note_joins_the_users_own_version_already_there(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    own_version(rpc, fake_openai, "meeting-write-up", NEXT_STEPS_FIRST)
    with closing(connect()) as database:
        brief_notes.add(
            database, "post", "Keep each topic to three bullets.", session_id=None, now=1
        )

        brief_notes_moved.move(database)

    write_up = rpc.call("skill.read", {"id": "personal:meeting-write-up"})["content"]
    assert NEXT_STEPS_FIRST in write_up and "Keep each topic to three bullets." in write_up


def brief_points(rpc: Rpc) -> list[Json]:
    """What "What Atlas knows" lists about the user's briefs."""
    return [p for p in rpc.call("memory.overview")["points"] if p["group"] == "briefs"]


def test_which_meetings_get_a_brief_shows_on_what_atlas_knows_to_forget_and_undo(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "UpdateBriefNotes",
        {"action": "set_meetings", "brief": "pre", "meetings": "external"},
    )

    [switch] = brief_points(rpc)
    assert switch["kind"] == "brief_meetings"
    assert switch["text"] == "Pre-meeting briefs: only meetings with someone outside your company"

    undo = rpc.call("memory.remove", {"id": switch["id"]})["undo"]
    assert brief_points(rpc) == []
    rpc.call("memory.restore", {"undo": undo})
    assert [p["text"] for p in brief_points(rpc)] == [
        "Pre-meeting briefs: only meetings with someone outside your company"
    ]


def test_forget_everything_keeps_the_switch(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    run_tool(
        fake_openai,
        rpc,
        "UpdateBriefNotes",
        {"action": "set_meetings", "brief": "post", "meetings": "external"},
    )

    rpc.call("rep.forget")

    assert [p["kind"] for p in brief_points(rpc)] == ["brief_meetings"]
