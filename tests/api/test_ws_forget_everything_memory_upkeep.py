"""Forget everything while the memory upkeep waits on its model call: when the answer comes, the
pass keeps nothing, no memory line, daily line or Rolodex note, from the user's chat or from a
line the Rolodex reading handed over from their own email, and the next hour's pass learns from
what the user says after it; a Forget everything that stops short leaves the upkeep running
(.scratch/atlas-memory/issues/23)."""

import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.memory.daily import Said
from atlas.memory.handover import hand_over
from atlas.store import rolodex_notes
from atlas.store.db import connect
from tests.api.memory_calls import entries_on_disk
from tests.api.memory_upkeep_calls import (
    answered_learning,
    upkeep_calls,
    upkeep_checked,
    user_says,
    wait_until,
)
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_memory_upkeep_call

SAID = "I live in Pune now, and Priya Shah moved to Lisbon"
EMAILED = "We now bill annually for every seat"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"memory_upkeep", "skill_review"}}


def test_forget_everything_during_an_upkeep_pass_keeps_nothing_the_pass_learned(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], SAID)
    emailed = Said("email", EMAILED, "t-billing", None, datetime.now(UTC), to="Priya Shah")
    handed = hand_over("Bills annually for every seat", "facts", emailed)
    assert handed is not None
    priya = answered_learning(
        "Priya Shah moved to Lisbon",
        "Priya Shah moved to Lisbon",
        kind="about_someone_else",
        section="facts",
    )
    hold = Hold()
    fake_openai.reply(
        hold,
        {
            "learnings": [
                answered_learning("I live in Pune now", "Lives in Pune"),
                {
                    **answered_learning(
                        "bill annually",
                        "Bills annually",
                        kind="fact",
                        section="facts",
                        in_message=SAID,
                    ),
                    "message_id": handed.id,
                    "words": EMAILED,
                },
                {**priya, "about": "Priya Shah", "about_kind": "person"},
            ]
        },
        when=is_memory_upkeep_call,
    )
    clock.now += timedelta(hours=1)
    hold.wait_reached()

    rpc.call("rep.forget")
    hold.release()
    time.sleep(0.5)

    assert entries_on_disk(isolated_home, "USER.md") == []
    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert not (isolated_home / "memories" / "daily").exists() or not any(
        (isolated_home / "memories" / "daily").iterdir()
    )
    with closing(connect()) as database:
        assert rolodex_notes.pending(database) == []

    user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], "Call me Viv")
    fake_openai.reply(
        {"learnings": [answered_learning("Call me Viv", "Viv", section="what_to_call_them")]},
        when=is_memory_upkeep_call,
    )
    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "the next pass")

    assert entries_on_disk(isolated_home, "USER.md") == ["What to call them: Viv"]
    assert len(upkeep_calls(fake_openai)) == 2


def test_a_forget_everything_that_stops_short_leaves_the_upkeep_running(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    user_md = isolated_home / "memories" / "USER.md"
    user_md.write_bytes(b"\xff not text")
    with pytest.raises(RpcError):
        rpc.call("rep.forget")
    user_md.unlink()

    user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], "Call me Viv")
    fake_openai.reply(
        {"learnings": [answered_learning("Call me Viv", "Viv", section="what_to_call_them")]},
        when=is_memory_upkeep_call,
    )
    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "the next pass")

    assert entries_on_disk(isolated_home, "USER.md") == ["What to call them: Viv"]
