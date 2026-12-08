"""P2-6: Read-only routine dry run, preserved memory on instruction edits, and memory reset."""

from __future__ import annotations

from atlas.tools.toolsets import TOOLSETS
from tests.api.rpc import Rpc
from tests.api.test_routine_memory import completed, saved
from tests.fakes.fake_openai import FakeOpenAI


def test_dry_run_uses_read_only_toolset_works_when_paused_and_preserves_memory(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Baseline weekly summary.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])

    rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
    fake_openai.reply("Dry run preview: would send 2 follow-ups.")
    answer = rpc.call("routine.run", {"routine_id": routine["id"], "dry_run": True})
    assert answer["status"] == "started"
    assert answer["task_id"] is not None
    completed(rpc, answer["task_id"])

    sent_tools = {tool["name"] for tool in fake_openai.requests[-1].get("tools", [])}
    for forbidden in (
        "SendEmail",
        "DraftExternalMessage",
        "SendSlackMessage",
        "EditCrmRecord",
        "UpdateRoutineProgress",
        "PublishResultCard",
        "Shell",
    ):
        assert forbidden not in sent_tools
        assert forbidden not in TOOLSETS["routine_dry_run"]

    listed = rpc.call("routine.list")["routines"][0]
    assert listed["memory"]["previous_result"] == "Baseline weekly summary."


def test_preserve_memory_keeps_progress_on_instruction_edit_and_reset_memory_clears_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = saved(rpc)
    fake_openai.reply("Kept prior findings.")
    completed(rpc, rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])

    updated = saved(
        rpc,
        id=routine["id"],
        instruction="Tightened routine instruction with same trigger",
        preserve_memory=True,
    )
    assert updated["memory"]["previous_result"] == "Kept prior findings."

    reset = rpc.call("routine.reset_memory", {"routine_id": routine["id"]})
    assert reset == {"accepted": True}
    after = rpc.call("routine.list")["routines"][0]
    assert after["memory"]["previous_result"] == ""
