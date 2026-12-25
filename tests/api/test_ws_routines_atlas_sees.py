"""What Atlas sees of the user's routines."""

import time
from contextlib import closing

from atlas.harness.chat_instructions import routines_now
from atlas.store.db import connect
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
