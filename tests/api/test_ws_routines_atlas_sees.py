"""What Atlas sees of the user's routines: the chat's <automation_status> lists the routines the
user has, as the Routines page does, never the routine behind an Open item's check, which is
Atlas's own; and UpdateRoutine says that getting a routine gives its next run and its latest runs
with what each found, which is how Atlas answers whether a routine ran and what it found."""

import time
from contextlib import closing

from atlas.harness.chat_instructions import routines_now
from atlas.store.db import connect
from atlas.tools.registry import assemble_tools
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI


def test_an_open_items_check_is_never_listed_among_the_users_routines(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    perform(fake_openai, rpc, session, {**TRACKED, "check_at": time.time() + 86400})
    saved = rpc.call(
        "routine.save",
        {
            "name": "Friday deals",
            "instruction": "Every Friday, tell me which deals slipped.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 5"},
        },
    )["routine"]

    with closing(connect()) as database:
        now = routines_now(database, "Your routines are in the latest <automation_status> reminder")

    listed = [line for line in now.splitlines() if line.startswith("- ")]
    assert [line.partition(" (")[0] for line in listed] == ["- Friday deals"]
    assert saved["id"] in now and "Pilot requested" not in now


def test_update_routine_says_get_gives_the_next_run_and_what_the_latest_runs_found() -> None:
    _, catalog = assemble_tools("chat")
    [tool] = [each for each in catalog if each["name"] == "UpdateRoutine"]

    assert (
        "get: id; returns the saved prompt, description, trigger and timing, its next run, and "
        "its latest runs with what each found" in tool["description"]
    )
    assert "did it run, and what did it find" in tool["description"]
