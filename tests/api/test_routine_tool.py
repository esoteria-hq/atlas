"""`UpdateRoutine` in chat and Compose: create, get, update, pause, resume, delete and run, saved
with no yes once the writing-routines skill was read in the same run
(docs/adr/2026-10-29-routines-save-without-a-yes.md), in Grok Bot's shape: a prompt, a schedule in
the user's local time or a trigger, and a timing the tool reports with the saved time."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.rolodex_page_seeds import page
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY

PIPELINE = {
    "name": "Monday pipeline",
    "prompt": "Review my pipeline for deals gone quiet. Tell me here; say nothing when "
    "nothing moved.",
    "schedule": "0 9 * * 1",
}


def results(fake_openai: FakeOpenAI, tool: str) -> list[dict[str, Any]]:
    """What each call of `tool` answered the model, in the order it was called."""
    calls: dict[str, str] = {}
    answered: dict[str, dict[str, Any]] = {}
    for request in fake_openai.requests:
        for part in request["input"]:
            if part.get("type") == "function_call" and part["name"] == tool:
                calls[part["call_id"]] = part["name"]
            if part.get("type") == "function_call_output" and part["call_id"] in calls:
                answered[part["call_id"]] = json.loads(part["output"])
    return [answered[call_id] for call_id in calls if call_id in answered]


def chat(rpc: Rpc, words: str) -> str:
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(session, words)
    return session


def test_create_is_refused_until_the_skill_is_read_and_then_saves_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **PIPELINE}))
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **PIPELINE}))
    fake_openai.reply("Saved: every Monday at 9 I review your pipeline and tell you here.")

    session = chat(rpc, "Every Monday at 9 review my pipeline")

    refused, saved = results(fake_openai, "UpdateRoutine")
    assert "writing-routines" in refused["error"]
    # No card shows it in the chat (2026-11-06): Atlas confirms it in its own words.
    assert "Confirm it" in saved["message"]
    assert "card" not in saved["message"]
    [routine] = rpc.call("routine.list")["routines"]
    assert (routine["name"], routine["enabled"]) == ("Monday pipeline", True)
    assert routine["trigger"]["cron"] == "0 9 * * 1"
    assert rpc.call("execution.list")["cards"] == []
    assert [r["id"] for r in rpc.call("routine.cards", {"session_id": session})["routines"]] == [
        routine["id"]
    ]


def test_a_schedule_whose_runs_fall_under_5_minutes_apart_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "create", **PIPELINE, "schedule": "*/2 * * * *"})
    )
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "create", **PIPELINE, "schedule": "*/5 * * * *"})
    )
    fake_openai.reply("Saved every five minutes.")

    chat(rpc, "Check my pipeline every two minutes")

    refused, saved = results(fake_openai, "UpdateRoutine")
    assert "5 minutes" in refused["error"]
    assert saved["routine"]["trigger"]["cron"] == "*/5 * * * *"
    assert [r["trigger"]["cron"] for r in rpc.call("routine.list")["routines"]] == ["*/5 * * * *"]


def saved_in_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A routine saved in a chat: the chat's id and the routine's."""
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **PIPELINE}))
    fake_openai.reply("Saved.")
    session = chat(rpc, "Every Monday at 9 review my pipeline")
    return session, str(rpc.call("routine.list")["routines"][0]["id"])


def test_get_returns_the_saved_text_and_update_edits_only_what_it_names(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, routine_id = saved_in_chat(fake_openai, rpc)
    changed = "Review my pipeline for deals gone quiet and deals due to close. Tell me here."
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "get"}))
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "get", "id": routine_id}))
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": routine_id, "prompt": changed})
    )
    fake_openai.reply("Changed.")
    rpc.submit(session, "Also include deals due to close")

    listed, one, updated = results(fake_openai, "UpdateRoutine")[1:]
    assert [r["name"] for r in listed["routines"]] == ["Monday pipeline"]
    assert "prompt" not in listed["routines"][0]
    assert "connected_accounts" in listed
    assert (one["name"], one["prompt"], one["state"]) == (
        "Monday pipeline",
        PIPELINE["prompt"],
        "on",
    )
    assert (one["schedule"], one["trigger"]["cron"], one["timing"]) == (
        "0 9 * * 1",
        "0 9 * * 1",
        "flexible",
    )
    assert (one["earlyMinutes"], one["lateMinutes"], one["ends_at"]) == (15, 15, None)
    assert one["recent_runs"] == []
    assert updated["routine"]["prompt"] == changed
    [routine] = rpc.call("routine.list")["routines"]
    assert (routine["instruction"], routine["trigger"]["cron"]) == (changed, "0 9 * * 1")


def test_pause_resume_and_delete_work_from_chat_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, routine_id = saved_in_chat(fake_openai, rpc)

    def say(action: str, words: str) -> dict[str, Any]:
        fake_openai.reply(ToolCall("UpdateRoutine", {"action": action, "id": routine_id}))
        fake_openai.reply("Done.")
        rpc.submit(session, words)
        return dict(rpc.call("routine.list", {"include_deleted": True})["routines"][0])

    assert say("pause", "Pause the pipeline routine")["enabled"] is False
    assert say("resume", "Turn it back on")["enabled"] is True
    assert say("delete", "Delete it")["deleted"] is True
    assert rpc.call("routine.list")["routines"] == []
    assert rpc.call("execution.list")["cards"] == []
    [card] = rpc.call("routine.cards", {"session_id": session})["routines"]
    assert (card["id"], card["deleted"]) == (routine_id, True)


def test_a_delete_in_chat_never_tells_atlas_the_routine_can_be_restored(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # ESO-438: the Routines page has no deleted routines to bring back, so the tool's answer must
    # not promise one, or Atlas passes the promise on to the user.
    session, routine_id = saved_in_chat(fake_openai, rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": routine_id}))
    fake_openai.reply("Deleted.")

    rpc.submit(session, "actually kill the monday pipeline thing, i'll do it myself")

    deleted = results(fake_openai, "UpdateRoutine")[-1]
    assert deleted["routine"]["state"] == "deleted"
    assert "restore" not in deleted["message"].lower()
    assert "set it up again" in deleted["message"]


def _item(text: str, check_at: datetime, why: str) -> ToolCall:
    return ToolCall(
        "UpdateOpenItems",
        file_call(
            {
                "action": "add",
                "text": text,
                "check_at": check_at.timestamp(),
                "check_reason": why,
                "evidence": "The user said so.",
            }
        ),
    )


@pytest.mark.parametrize("action", ["delete", "pause"])
def test_a_reminder_deleted_or_paused_names_the_items_and_pages_that_count_on_it(
    fake_openai: FakeOpenAI, rpc: Rpc, action: str
) -> None:
    # ESO-526: a deal's Open item and Rolodex pages kept "the user's 9am call with Sarah" after
    # the user deleted their reminder to call her, and Atlas told them about the call next day.
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Call Sarah",
                "prompt": "Remind me to call Sarah about the 18% ask.",
                "at": "2026-10-10T09:00",
            },
        )
    )
    fake_openai.reply(
        _item(
            "Northwind renewal at 84k",
            datetime(2026, 10, 10, 10, 0, tzinfo=UTC),
            "user's 9am call with Sarah is set; check how it went",
        )
    )
    fake_openai.reply(
        _item(
            "Fabrikam MSA signature",
            datetime(2026, 10, 12, 14, 0, tzinfo=UTC),
            "Tom promised the signed MSA by Monday 2pm",
        )
    )
    fake_openai.reply("I'll remind you at 9 tomorrow.")
    chat(rpc, "remind me tmrw 9am to call sarah re the 18% thing")
    [saved] = results(fake_openai, "UpdateRoutine")
    with closing(connect()) as database:
        [northwind] = [i.id for i in open_items.open_now(database) if "Northwind" in i.text]
    page("people/sarah-chen.md", "You have a call with her at 9.00.", name="Sarah Chen")
    page("people/dan-ruiz.md", "The user planned to call him on Oct 10th.", name="Dan Ruiz")
    page("companies/fabrikam.md", "Tom signs the MSA on 12 October at 2pm.", name="Fabrikam")
    page("people/octavia-lane.md", "Octavia 10 years at Fabrikam.", name="Octavia Lane")

    fake_openai.reply(ToolCall("UpdateRoutine", {"action": action, "id": saved["routine"]["id"]}))
    fake_openai.reply("Done.")
    chat(rpc, "nvm, drop the reminder to call sarah")

    answered = results(fake_openai, "UpdateRoutine")[-1]
    assert [item["id"] for item in answered["open_items"]] == [northwind]
    assert "Northwind renewal at 84k" in answered["open_items"][0]["heading"]
    assert answered["open_items"][0]["lines"] == [
        "user's 9am call with Sarah is set; check how it went"
    ]
    assert answered["rolodex_pages"] == [
        {
            "path": "people/dan-ruiz.md",
            "name": "Dan Ruiz",
            "lines": ["The user planned to call him on Oct 10th."],
        },
        {
            "path": "people/sarah-chen.md",
            "name": "Sarah Chen",
            "lines": ["You have a call with her at 9.00."],
        },
    ]
    said = "no reminder any more" if action == "delete" else "the reminder is paused"
    assert said in answered["message"]
    assert "UpdateOpenItems" in answered["message"] and "UpdateRolodex" in answered["message"]


def test_a_recurring_routine_deleted_names_no_meeting_that_shares_its_hour(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A daily 9am routine is not a reminder of any 9am meeting: only its name counts for it.
    session, routine_id = saved_in_chat(fake_openai, rpc)
    page("companies/acme.md", "Booked: a 9am demo with Acme every Monday.", name="Acme")
    page("companies/globex.md", "Its Monday pipeline review flags Globex.", name="Globex")
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": routine_id}))
    fake_openai.reply("Deleted.")

    rpc.submit(session, "delete the pipeline routine")

    deleted = results(fake_openai, "UpdateRoutine")[-1]
    assert [page["path"] for page in deleted["rolodex_pages"]] == ["companies/globex.md"]
    assert "open_items" not in deleted or deleted["open_items"] == []


def test_a_morning_brief_deleted_in_chat_is_told_to_come_back_with_its_switch(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The Morning brief's switch on Routines brings a deleted one back (`brief.configure`), so its
    # answer says so instead of "set it up again".
    rpc.call("brief.settings")
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": "brief:morning"}))
    fake_openai.reply("Deleted.")

    chat(rpc, "stop my morning brief")

    deleted = results(fake_openai, "UpdateRoutine")[-1]
    assert deleted["routine"]["state"] == "deleted"
    assert "Morning brief switch" in deleted["message"]
    assert "set it up again" not in deleted["message"]
    assert rpc.call("brief.configure", {"morning": True})["morning"] is True


def test_compose_saves_a_routine_after_reading_the_skill(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **PIPELINE}))
    fake_openai.reply("Saved.")

    rpc.call(
        "compose.submit",
        {
            "instruction": "Every Monday at 9 review my pipeline",
            "screen": {"app": "Mail", "title": "Pipeline"},
        },
    )
    rpc.events_until_complete()

    [routine] = rpc.call("routine.list")["routines"]
    assert routine["name"] == "Monday pipeline"


def test_run_starts_a_run_of_the_routine_now_when_the_user_asks_in_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, routine_id = saved_in_chat(fake_openai, rpc)
    fake_openai.reply("Nothing moved.", when=lambda body: "# Running a routine" in json.dumps(body))
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "run", "id": routine_id}))
    fake_openai.reply("Running it now.")

    rpc.submit(session, "Run the pipeline routine now")

    ran = results(fake_openai, "UpdateRoutine")[-1]
    assert "error" not in ran, ran
    assert "started now" in ran["message"]
    [routine] = rpc.call("routine.list")["routines"]
    assert len(routine["runs"]) == 1


def test_creating_a_routine_at_8am_saves_its_cron_flexibly_and_reports_the_time(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Morning brief",
                "prompt": "Brief me on today's meetings. Tell me here.",
                "schedule": "0 8 * * *",
            },
        )
    )
    fake_openai.reply("Saved for 8am every day, give or take a few minutes.")

    chat(rpc, "Brief me every morning at 8am")

    [saved] = results(fake_openai, "UpdateRoutine")
    routine = saved["routine"]
    assert (routine["schedule"], routine["timing"]) == ("0 8 * * *", "flexible")
    assert (routine["earlyMinutes"], routine["lateMinutes"]) == (15, 15)
    # The clock reads Friday 9 October 2026, 15:00 UTC: its next run is the next day at 8.
    assert routine["next_at"] == datetime(2026, 10, 10, 8, 0, tzinfo=UTC).timestamp()
    assert "October 10, 2026, 08:00" in routine["next_run"]
    assert "saved time" in saved["message"]
    [listed] = rpc.call("routine.list")["routines"]
    assert listed["trigger"]["cron"] == "0 8 * * *"


def test_a_dated_one_off_is_exact_and_a_moved_routine_keeps_its_timing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Call Sam",
                "prompt": "Remind me to call Sam.",
                "at": "2026-10-12T10:00",
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {"action": "create", **PIPELINE, "timing": "flexible", "lateMinutes": 0},
        )
    )
    fake_openai.reply("Saved both.")
    session = chat(rpc, "Remind me Monday at 10 to call Sam, and review my pipeline Mondays")
    once, weekly = (saved["routine"] for saved in results(fake_openai, "UpdateRoutine"))
    assert once["timing"] == "exact" and "earlyMinutes" not in once

    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine", {"action": "update", "id": weekly["id"], "schedule": "0 10 * * 1"}
        )
    )
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": once["id"], "timing": "flexible"})
    )
    fake_openai.reply("Moved.")
    rpc.submit(session, "Make the pipeline review 10am, and the reminder needn't be sharp")

    moved, loosened = (saved["routine"] for saved in results(fake_openai, "UpdateRoutine")[2:])
    assert (moved["schedule"], moved["timing"]) == ("0 10 * * 1", "flexible")
    assert (moved["earlyMinutes"], moved["lateMinutes"]) == (15, 0)
    assert (loosened["timing"], loosened["earlyMinutes"]) == ("flexible", 15)


def test_minutes_are_refused_for_an_exact_routine(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {"action": "create", **PIPELINE, "timing": "exact", "earlyMinutes": 5},
        )
    )
    fake_openai.reply("I couldn't save that.")

    chat(rpc, "Every Monday at 9 sharp review my pipeline")

    [refused] = results(fake_openai, "UpdateRoutine")
    assert "flexible" in refused["error"]
    assert rpc.call("routine.list")["routines"] == []


def test_an_old_routine_call_resolves_through_its_old_tool_name(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "routine",
            {
                "action": "create",
                "name": "Webhook watch",
                "instruction": "Tell me what the webhook posted.",
                "event": {"source": "custom.webhook"},
            },
        )
    )
    fake_openai.reply("Saved.")

    chat(rpc, "When our webhook posts, tell me")

    [saved] = results(fake_openai, "UpdateRoutine")
    assert saved["routine"]["prompt"] == "Tell me what the webhook posted."
    assert saved["routine"]["trigger"]["source"] == "custom.webhook"


def test_a_page_trigger_is_watched_on_its_schedule(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Pricing watch",
                "prompt": "Tell me when Acme's pricing changes; say nothing otherwise.",
                "trigger": {"type": "page", "url": "https://acme.example/pricing"},
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Pricing watch",
                "prompt": "Tell me when Acme's pricing changes; say nothing otherwise.",
                "schedule": "@daily",
                "trigger": {"type": "page", "url": "https://acme.example/pricing"},
            },
        )
    )
    fake_openai.reply("Saved.")

    chat(rpc, "Watch Acme's pricing page")

    refused, saved = results(fake_openai, "UpdateRoutine")
    assert "schedule" in refused["error"]
    assert saved["routine"]["schedule"] == "0 0 * * *"
    assert saved["routine"]["trigger"]["watches"] == [
        {"kind": "page", "url": "https://acme.example/pricing"}
    ]
