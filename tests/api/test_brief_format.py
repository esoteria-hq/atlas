"""A lasting change to a brief, asked for in a reply on the brief's card, is the user's own version
of its skill, which every later brief of that kind follows until UpdateSkill delete puts the default
back (docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md)."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest

from tests.api.rpc import Json, Rpc
from tests.api.test_brief_run_now import meeting
from tests.api.test_ws_card_worth import ACCOUNT
from tests.api.test_ws_card_worth import connected as connected
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import HANG_GUARD

WHY_FIRST = (
    "---\nname: meeting-brief\ndescription: Meeting preparation that opens with why we're "
    "meeting\nsources: [calendar, email, crm]\n---\nStart with why we're meeting, in one line."
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


@pytest.fixture(autouse=True)
def acme_review(rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock) -> None:
    rpc.call("brief.configure", {"morning": False})
    fake_google.calendar(ACCOUNT).add(
        meeting("Acme pilot review", clock.now + timedelta(days=2), "priya@acme.com")
    )


def pre_meeting_brief(rpc: Rpc, fake_openai: FakeOpenAI) -> tuple[Json, Json]:
    """Run now on the pre-meeting brief: its finished card and the request its run made."""
    fake_openai.reply("Preparation for the Acme pilot review.")
    before = len(fake_openai.requests)
    task_id = rpc.call("routine.run", {"routine_id": "brief:pre"})["task_id"]
    card = settled(rpc, task_id)
    assert card["task"]["status"] == "completed", json.dumps(card["task"])
    return card, fake_openai.requests[before]


def settled(rpc: Rpc, task_id: str, followup: str | None = None) -> Json:
    """The card once its run (or its follow-up `followup`) is no longer ready or running."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card: Json = rpc.call("execution.get", {"task_id": task_id})["card"]
        task = (
            next(t for t in card["followups"] if t["id"] == followup) if followup else card["task"]
        )
        if task["status"] not in {"ready", "running"}:
            return card
        assert time.monotonic() < deadline, json.dumps(task)
        time.sleep(0.02)


def skill_of(rpc: Rpc, card: Json) -> str:
    document = next(d for d in rpc.call("document.list")["documents"] if d["task_id"] == card["id"])
    return str(document["skill_id"])


def test_a_whole_brief_written_the_users_way_shapes_every_later_brief_until_reset(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": WHY_FIRST}})

    card, request = pre_meeting_brief(rpc, fake_openai)
    assert skill_of(rpc, card) == "personal:meeting-brief"
    assert "Start with why we're meeting" in prompt_sent(request)

    version = rpc.call("skill.read", {"id": "personal:meeting-brief"})["version"]
    reset = run_tool(
        fake_openai, rpc, "UpdateSkill", {"name": "meeting-brief", "expected_version": version}
    )
    assert "Atlas's own applies again" in reset.result["message"]

    card, request = pre_meeting_brief(rpc, fake_openai)
    assert skill_of(rpc, card) == "bundled:meeting-brief"
    assert "Start with why we're meeting" not in prompt_sent(request)


def test_a_briefs_own_run_cannot_change_how_briefs_are_made(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """A brief reads other people's email and calendar; nothing in them may save a skill."""
    save = {
        "namespace": "atlas",
        "toolName": "UpdateSkill",
        "arguments": {"files": {"SKILL.md": WHY_FIRST}},
    }
    fake_openai.reply(ToolCall("CallDynamicTool", save, call_id="save"))
    pre_meeting_brief(rpc, fake_openai)

    assert "UpdateSkill" in tool_output(fake_openai, "save")["error"]
    later, request = pre_meeting_brief(rpc, fake_openai)
    assert skill_of(rpc, later) == "bundled:meeting-brief"
    assert "Start with why we're meeting" not in prompt_sent(request)


def test_a_reply_on_a_brief_saves_the_users_own_version_and_can_take_it_back(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    card, _ = pre_meeting_brief(rpc, fake_openai)
    why_first = "Start with why we're meeting, in one line."
    save = {
        "action": "write",
        "name": "meeting-brief",
        "description": "Meeting preparation",
        "body": f"# Meeting brief\n\n{why_first}",
    }

    fake_openai.reply(ToolCall("UpdateSkill", save, call_id="save"))
    fake_openai.reply("Saved: your meeting briefs now open with why you're meeting.")
    before = len(fake_openai.requests)
    asked = rpc.call(
        "execution.ask",
        {"task_id": card["id"], "text": "From now on, start my meeting briefs with why we meet."},
    )
    settled(rpc, card["id"], asked["task_id"])

    discussion = fake_openai.requests[before]
    assert "UpdateSkill" in {t["name"] for t in discussion["tools"]}
    assert "every later brief of this kind is their own version" in prompt_sent(discussion)
    assert "error" not in tool_output(fake_openai, "save")

    later, request = pre_meeting_brief(rpc, fake_openai)
    assert skill_of(rpc, later) == "personal:meeting-brief"
    assert why_first in prompt_sent(request)

    version = rpc.call("skill.read", {"id": "personal:meeting-brief"})["version"]
    fake_openai.reply(
        ToolCall(
            "UpdateSkill",
            {"action": "delete", "name": "meeting-brief", "expected_version": version},
            call_id="undo",
        )
    )
    fake_openai.reply("Your meeting briefs are back to how Atlas writes them.")
    asked = rpc.call("execution.ask", {"task_id": later["id"], "text": "Drop that change."})
    settled(rpc, later["id"], asked["task_id"])

    assert "error" not in tool_output(fake_openai, "undo")
    back, request = pre_meeting_brief(rpc, fake_openai)
    assert skill_of(rpc, back) == "bundled:meeting-brief"
    assert why_first not in prompt_sent(request)
