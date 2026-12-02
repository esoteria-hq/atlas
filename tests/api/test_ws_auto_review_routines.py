"""Auto Review checks UpdateRoutine's writes and starts, preserving read-only access, and a standing
check added, which every round then runs unwatched."""

from typing import Any

import pytest

from atlas.store import heartbeat_file
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.api.test_routine_tool import PIPELINE
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import blocked, proposed, review, reviewed
from tests.fakes.side_calls import is_side_call


def _saved(rpc: Rpc) -> dict[str, Any]:
    return rpc.call(
        "routine.save",
        {
            "name": PIPELINE["name"],
            "instruction": PIPELINE["prompt"],
            "trigger": {"kind": "schedule", "cron": PIPELINE["schedule"], "timezone": "UTC"},
        },
    )["routine"]


@pytest.mark.parametrize("action", ["create", "update", "resume", "run"])
def test_routine_writes_and_starts_are_checked_before_they_change_state(
    action: str, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    saved = _saved(rpc)
    rpc.call("routine.set", {"routine_id": saved["id"], "enabled": False})
    before = rpc.call("routine.list")
    args: dict[str, Any] = (
        {"action": action, **PIPELINE}
        if action == "create"
        else {"action": action, "id": saved["id"]}
    )
    if action == "update":
        args["prompt"] = "Review deals due to close. Tell me here."
    reason = "This sets up work nobody asked for."
    review(fake_openai, blocked(reason))
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", args))
    fake_openai.reply("I left the routine unchanged.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Check my pipeline routine")

    [checked] = reviewed(fake_openai)
    assert proposed(checked)["tool"] == "UpdateRoutine"
    assert proposed(checked)["arguments"] == args
    if action in {"create", "update"}:
        assert proposed(checked)["write_provenance"] == "user"
    if action == "create":
        assert "saved_routine" not in proposed(checked)
    else:
        # The reviewer sees the routine it changes or starts as saved, not only the call.
        assert proposed(checked)["saved_routine"]["prompt"] == PIPELINE["prompt"]
        assert proposed(checked)["saved_routine"]["enabled"] is False
    if action == "update":
        assert proposed(checked)["saved_routine_diff"] == {
            "prompt": {"saved": PIPELINE["prompt"], "new": args["prompt"]}
        }
    else:
        assert "saved_routine_diff" not in proposed(checked)
    assert rpc.call("routine.list") == before
    assert rpc.call("approval.list")["cards"] == []


@pytest.mark.parametrize(
    ("action", "receipt_text"),
    [
        ("create", "Saved the routine “Monday pipeline”"),
        ("update", "Updated the routine “Monday pipeline”"),
        ("resume", "Resumed the routine “Monday pipeline”"),
        ("run", "Ran the routine “Monday pipeline”"),
    ],
)
def test_allowed_routine_changes_run_and_leave_their_own_receipt(
    action: str, receipt_text: str, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    saved = _saved(rpc)
    if action == "resume":
        rpc.call("routine.set", {"routine_id": saved["id"], "enabled": False})
    args: dict[str, Any] = (
        {"action": action, **PIPELINE}
        if action == "create"
        else {"action": action, "id": saved["id"]}
    )
    if action == "update":
        args["prompt"] = "Review deals due to close. Tell me here."
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", args))
    fake_openai.reply("Done.")
    fake_openai.fallback_reply("The routine finished.", when=lambda body: not is_side_call(body))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make this routine change now")

    [checked] = reviewed(fake_openai)
    assert proposed(checked)["arguments"] == args
    records = rpc.call("trail.list", {"kind": "did"})["records"]
    [receipt] = [record for record in records if record["id"].startswith("reviewed:")]
    assert receipt["text"] == receipt_text
    # Asked for in the user's chat: Auto Review let it go because the user asked, as Grok Bot's
    # reviewer is "very relaxed" for a routine the user asked for (PERMISSIONS.md:164).
    assert receipt["by"] == {"kind": "asked", "name": None}
    # A routine is Atlas's own work: on What Atlas did, never a Result on Home.
    assert receipt["went_without_card"] is False
    routines = rpc.call("routine.list")["routines"]
    if action == "create":
        assert len(routines) == 2
    elif action == "update":
        assert routines[0]["instruction"] == args["prompt"]
    elif action == "resume":
        assert routines[0]["enabled"] is True
    else:
        assert len(routines[0]["runs"]) == 1


def test_get_pause_and_reversible_delete_skip_review(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    saved = _saved(rpc)
    for action in ("get", "pause", "delete"):
        fake_openai.reply(ToolCall("UpdateRoutine", {"action": action, "id": saved["id"]}))
    fake_openai.reply("Read, paused and deleted the routine.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Read this routine, pause it and delete it")

    assert reviewed(fake_openai) == []
    assert rpc.call("routine.list")["routines"] == []
    [routine] = rpc.call("routine.list", {"include_deleted": True})["routines"]
    assert routine["deleted"] is True
    assert rpc.call("approval.list")["cards"] == []


def test_a_standing_check_added_is_checked_first_and_a_block_saves_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    add = {"action": "add", "check": "Tell me if a big customer goes quiet."}
    review(fake_openai, blocked("This sets up a watch nobody asked for."))
    fake_openai.reply(ToolCall("UpdateStandingChecks", add))
    fake_openai.reply("I didn't add it.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Keep an eye on my big customers")

    [checked] = reviewed(fake_openai)
    assert proposed(checked)["tool"] == "UpdateStandingChecks"
    assert proposed(checked)["arguments"] == add
    assert proposed(checked)["write_provenance"] == "user"
    assert heartbeat_file.checks() == []
