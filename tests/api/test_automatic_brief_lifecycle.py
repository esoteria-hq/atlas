"""Automatic brief switches preserve and pause their goal-bounded follow-ups."""

import pytest

from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import follow_up
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def app_options() -> dict[str, object]:
    return {"run_briefs": True}


@pytest.mark.parametrize("still_running", [False, True])
def test_brief_switch_pauses_and_resumes_derived_work_without_stopping_its_goal(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, still_running: bool
) -> None:
    from datetime import UTC, datetime

    from atlas import config
    from tests.api.test_briefs import wait_documents
    from tests.fakes.fake_openai import Hold

    config.save_rep_timezone("UTC")
    rpc.call("brief.settings")
    creates(fake_openai, follow_up(clock))
    hold = Hold()
    if still_running:
        fake_openai.reply(hold, "# First move\nReminder saved.")
    else:
        fake_openai.reply("# First move\nReminder saved.")
    clock.now = datetime(2026, 10, 10, 6, 0, tzinfo=UTC)
    try:
        if still_running:
            hold.wait_reached()
        else:
            wait_documents(rpc, 1)
        saved = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
        assert saved["automation"]["origins"][0]["source_routine_id"] == "brief:morning"
        rpc.call("brief.configure", {"morning": False})
        paused = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == saved["id"])
        assert paused["enabled"] is False
        assert paused["automation"]["state"] == "paused"
        rpc.call("brief.configure", {"morning": True})
        resumed = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == saved["id"])
        assert resumed["enabled"] is True
        assert resumed["automation"]["state"] == "active"
    finally:
        hold.release()


def test_restoring_a_deleted_brief_starts_new_editions_without_reviving_stopped_followups(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    from atlas import config
    from tests.api.test_briefs import wait_documents

    config.save_rep_timezone("UTC")
    rpc.call("brief.settings")
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("# First move\nReminder saved.")
    clock.now = datetime(2026, 10, 10, 6, 0, tzinfo=UTC)
    wait_documents(rpc, 1)
    saved = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    rpc.call("routine.delete", {"routine_id": "brief:morning"})
    rpc.call("brief.configure", {"morning": True})
    fake_openai.reply("# First move\nA fresh morning edition.")
    clock.now = datetime(2026, 10, 11, 6, 0, tzinfo=UTC)
    wait_documents(rpc, 2)
    same = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == saved["id"])
    assert same["enabled"] is False
    assert same["automation"]["state"] == "stopped"
