"""Every Round slot of the user's day is accounted for: it ran, or it was skipped (and why), or
it was missed while Atlas wasn't running. A Round that ends without its note says so, and an Open
item check a Round set going names that Round."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import config, paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import rounds, runs
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import file_call
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_rounds import at, openings, quiet, wait_rounds, wait_until
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def _skipped(day: int = 9) -> dict[str, tuple[str, str]]:
    """Each slot of the day that didn't run: its hour, whether skipped or missed, and why."""
    with closing(connect()) as database:
        return {
            f"{int((slot.slot_at % 86400) // 3600):02d}:00": (slot.state, slot.reason)
            for slot in rounds.slots(
                database, since=at(0, day=day).timestamp(), until=at(0, day=day + 1).timestamp()
            )
        }


def test_a_slot_with_proactivity_off_is_skipped_saying_so(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    config.save_rep_timezone("UTC")

    clock.now = at(9)
    quiet()

    assert _skipped() == {"09:00": ("skipped", "proactivity is off")}


def test_no_slot_is_taken_before_the_users_time_zone_is_known(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # 14:02 UTC is inside a UTC day but 19:32 in Kolkata, the user's zone the desktop saves next.
    clock.now = at(14, 2)
    quiet()

    assert _skipped() == {}
    assert openings(fake_openai) == []

    fake_openai.reply("Nothing needs the user.")
    config.save_rep_timezone("Asia/Kolkata")
    wait_rounds(fake_openai, 1)
    with closing(connect()) as database:
        last = rounds.last(database)
    # The user's own 19:00 slot, never a UTC 14:00 one.
    assert last is not None and last.occurrence == "round:2026-10-09T13:30:00+00:00"
    assert _skipped() == {}


def test_a_slot_held_by_a_round_still_at_work_says_so_until_it_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hold = Hold()
    fake_openai.reply(hold, "Nothing needs the user.")
    clock.now = at(9)
    hold.wait_reached()
    try:
        clock.now = at(10, 5)
        quiet()
        assert _skipped() == {"10:00": ("skipped", "the last Round is still at work")}
        fake_openai.reply("Nothing needs the user.")
    finally:
        hold.release()

    wait_rounds(fake_openai, 2)
    assert _skipped() == {}


def test_the_days_first_slot_waiting_for_the_morning_brief_says_so(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning_time": "08:30"})

    clock.now = at(8, 5)
    quiet()

    assert _skipped() == {"08:00": ("skipped", "the day's first Round waits for the morning brief")}


def test_slots_that_passed_while_atlas_was_down_are_missed(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    def engine() -> Any:
        return create_app(
            openai=fake_openai.client(),
            providers=Providers(),
            clock=clock,
            own_work={"rounds", "tidy_up"},
            run_briefs=False,
            learn_your_voice=False,
        )

    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    with rep_client(engine()) as browser, browser.websocket_connect("/ws"):
        clock.now = at(9)
        wait_rounds(fake_openai, 1)
    clock.now = at(12, 10)
    fake_openai.reply("Nothing needs the user.")

    with rep_client(engine()) as browser, browser.websocket_connect("/ws"):
        wait_rounds(fake_openai, 2)

    assert _skipped() == {
        "10:00": ("missed", "Atlas wasn't running"),
        "11:00": ("missed", "Atlas wasn't running"),
    }


def test_a_round_that_left_no_note_says_so_in_its_outcome(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    wait_rounds(fake_openai, 1)

    def ended() -> list[runs.Run]:
        with closing(connect()) as database:
            return [run for run in runs.recent(database, trigger="round") if run.outcome]

    wait_until(lambda: bool(ended()))
    [run] = ended()
    assert (run.outcome_reason or "").startswith("it left no Round note")


@pytest.mark.parametrize("app_options", [{"run_briefs": True, "own_work": {"rounds", "tidy_up"}}])
def test_a_check_a_round_set_going_names_the_round_in_its_trace(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    app_options: dict[str, Any],
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    tracked = {
        "action": "add",
        "goal_key": "acme-po",
        "text": "Pricing sent to Acme; their PO is owed.",
        "done_when": "Acme's PO has arrived.",
        "next": "Chase the PO.",
        "waiting_on": "them",
        "check_at": (clock() + timedelta(days=20)).timestamp(),
        "evidence": "The rep asked to track Acme's PO.",
    }
    item = perform(fake_openai, rpc, session, tracked)["item"]["id"]
    into_an_ask_box(session)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item,
                    "expected_revision": 1,
                    "check_at": at(9, 30).timestamp(),
                    "evidence": "Acme's reply is three days overdue.",
                }
            ),
        )
    )
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's check is on its PO at 09:30."}))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "title": "Acme's PO is late"}))
    fake_openai.reply("Nothing needs the user.")

    def ended(toolset: str) -> list[runs.Run]:
        with closing(connect()) as database:
            return [run for run in runs.recent(database, toolset=toolset) if run.ending]

    clock.now = at(9)
    wait_until(lambda: bool(ended("round")))
    clock.now = at(9, 30)
    wait_until(lambda: bool(rpc.call("execution.list")["cards"]))
    wait_until(lambda: bool(ended("wake_up")))

    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    with closing(connect()) as database:
        [check] = ended("wake_up")
        [round_run] = ended("round")
        copy = trace_copy.copier(http=fake_langfuse.client)
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())

    def metadata(run_id: str) -> dict[str, str]:
        root = fake_langfuse.traces()[run_id][0]
        said = {each["key"]: next(iter(each["value"].values())) for each in root["attributes"]}
        return {
            key.removeprefix("langfuse.trace.metadata."): value
            for key, value in said.items()
            if key.startswith("langfuse.trace.metadata.")
        }

    slot = "round:" + at(9).isoformat()
    assert metadata(round_run.id)["round_slot"] == slot
    assert metadata(check.id)["open_item"] == item
    assert metadata(check.id)["set_by_round"] == slot
