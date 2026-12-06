"""Rounds: Atlas's regular look over everything the rep has going on, hourly through the rep's own
day. A slot runs once and is never replayed, waits for a round still at work and for the day's
morning brief, and opens with Atlas's own account of where things stand. A round triages and
brings no card: an item that needs work now gets a Wake-up, which brings the card."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.harness import chat_sections
from atlas.harness.chat_sections import SAFETY
from atlas.harness.coordinator_prompt import ROUND_OPENING
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.google_accounts import connect_google
from tests.api.memory_calls import write_entries
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.outside_words import outside_words
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


ROUNDS = "# Doing rounds"


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def openings(fake: FakeOpenAI) -> list[str]:
    """Each round's first message, in the order the rounds began."""
    return [
        str(conversation(body)[0]["content"])
        for body in fake.requests
        if ROUNDS in prompt_sent(body)
        and not any(part.get("type") == "function_call_output" for part in body["input"])
    ]


def wait_until(holds: Callable[[], bool]) -> None:
    """Long enough that only a hang fails it on a machine busy with parallel tests."""
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def wait_rounds(fake: FakeOpenAI, count: int) -> list[str]:
    wait_until(lambda: len(openings(fake)) >= count)
    return openings(fake)


def quiet() -> None:
    """Long enough for the engine's upkeep to pass more than once."""
    time.sleep(0.7)


def test_rounds_run_hourly_through_the_reps_own_day_and_follow_them_abroad(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    quiet()
    assert openings(fake_openai) == []

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(12)  # 8:00 in New York
    wait_rounds(fake_openai, 1)
    clock.now = at(12, 40)
    quiet()
    assert len(openings(fake_openai)) == 1

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(13)
    wait_rounds(fake_openai, 2)
    # In London it is 14:00, the hour whose round just ran.
    config.save_rep_timezone("Europe/London")
    quiet()
    assert len(openings(fake_openai)) == 2

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(14)
    opening = wait_rounds(fake_openai, 3)[2]
    assert "Not a message from the user" in opening.split("\n")[0]
    clock.now = at(19)  # 20:00 in London: the day is over
    quiet()
    clock.now = at(23, 30)
    quiet()
    assert len(openings(fake_openai)) == 3


def test_a_round_atlas_could_not_do_is_not_replayed(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(15, 20)

    wait_rounds(fake_openai, 1)
    quiet()
    assert len(openings(fake_openai)) == 1


def test_a_round_still_at_work_holds_back_the_next(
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
        assert len(openings(fake_openai)) == 1
        fake_openai.reply("Nothing needs the user.")
    finally:
        hold.release()

    wait_rounds(fake_openai, 2)


def test_a_round_waiting_on_its_subagent_holds_back_the_next(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Read the Acme thread",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        child, "Acme replied.", when=lambda body: "Your assignment:" in prompt_sent(body)
    )
    clock.now = at(9)
    child.wait_reached()
    try:
        wait_until(lambda: any(t["status"] == "waiting" for t in rpc.call("task.list")["tasks"]))
        clock.now = at(10, 5)
        quiet()
        assert len(openings(fake_openai)) == 1
        fake_openai.reply("The Subagent found Acme's reply.")
        fake_openai.reply("Nothing needs the user.")
    finally:
        child.release()

    wait_rounds(fake_openai, 2)


def test_a_round_left_waiting_on_the_user_doesnt_hold_back_the_next(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    wait_until(lambda: not _running(rpc))
    # A round has no card to show a sign-in on, so nothing would ever end this wait.
    with closing(connect()) as database, database:
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='sign-in' "
            "WHERE id=(SELECT task_id FROM rounds)"
        )
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(10, 5)

    wait_rounds(fake_openai, 2)


@pytest.mark.parametrize("app_options", [{"run_briefs": True, "own_work": {"rounds", "tidy_up"}}])
def test_the_first_round_of_the_day_waits_for_the_morning_brief(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning_time": "08:30"})
    hold = Hold()
    fake_openai.reply(hold, "# Your morning\nThe Acme renewal call is at 11.")
    clock.now = at(8, 5)
    quiet()
    assert openings(fake_openai) == []

    clock.now = at(8, 30)
    hold.wait_reached()
    try:
        quiet()
        assert openings(fake_openai) == []
        fake_openai.reply("Nothing beyond the brief.")
    finally:
        hold.release()

    [opening] = wait_rounds(fake_openai, 1)
    assert "The Acme renewal call is at 11." in opening


@pytest.mark.parametrize("app_options", [{"run_briefs": True, "own_work": {"rounds", "tidy_up"}}])
def test_a_morning_brief_that_never_settles_holds_the_first_round_only_through_its_window(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning_time": "08:30"})
    hold = Hold()
    fake_openai.reply(hold, "# Your morning\nThe Acme renewal call is at 11.")
    clock.now = at(8, 30)
    hold.wait_reached()
    try:
        clock.now = at(10, 25)
        quiet()
        assert openings(fake_openai) == []
        fake_openai.reply("Nothing needs the user.")

        clock.now = at(10, 31)

        wait_rounds(fake_openai, 1)
    finally:
        hold.release()


@pytest.mark.parametrize("app_options", [{"run_briefs": True, "own_work": {"rounds", "tidy_up"}}])
def test_with_the_morning_brief_off_the_first_round_comes_at_the_start_of_the_day(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(8, 1)

    wait_rounds(fake_openai, 1)


def test_a_round_sees_every_open_item_and_its_standing_checks_but_not_apps_with_notices(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    items = [
        an_open_item(f"follow-{number}", f"Follow up customer number {number}.")
        for number in range(25)
    ]
    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    [first] = wait_rounds(fake_openai, 1)
    with mac_on_the_line(client, "imessage", "apple_notes"):
        clock.now = at(10)
        second = wait_rounds(fake_openai, 2)[1]

    for number, item in enumerate(items):
        assert item in first and f"Follow up customer number {number}." in first
    assert "25 open" in first
    # Gmail, Calendar and the Mac tell Atlas of their changes: a round never goes over them again.
    assert account not in first and "Gmail" not in first
    assert "iMessage" not in second
    assert "Watch for any charge over $100" in first
    # A standing check's finding goes to a Wake-up for its Open item.
    assert "StartWakeUp" in first and "Next check now" not in first
    assert "This is the first round" in first


def test_the_last_rounds_note_reaches_the_next_round(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    note = "Went over Gmail; the Acme reply is still owed, its check runs tomorrow."
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": note}))
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    wait_until(lambda: len(fake_openai.requests) >= 1 and not _running(rpc))
    clock.now = at(10)
    second = wait_rounds(fake_openai, 2)[1]

    assert note in second
    assert "09:00" in second


def _running(rpc: Rpc) -> bool:
    return any(task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"])


def test_a_round_brings_no_card_of_its_own_so_cannot_send(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    send = {
        "platform": "email",
        "account": "rep@acme.com",
        "to": ["priya@acme.com"],
        "subject": "Thursday",
        "body": "Thursday works.",
    }
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "DraftExternalMessage", "arguments": send},
        )
    )
    fake_openai.reply("Nothing needs the user.")
    sent_before = len(fake_google.requests)

    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    wait_until(lambda: len(fake_openai.requests) >= 2 and not _running(rpc))

    outputs = [
        part["output"]
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert outputs and "StartWakeUp" in outputs[-1]
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("execution.list")["cards"] == []
    names = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert "WriteRoundNote" in names and not names & {"PublishResultCard", "AskUserQuestion"}
    assert not [r for r in fake_google.requests[sent_before:] if r.url.path.endswith("/send")]


def test_switching_proactivity_off_stops_rounds(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    config.save_rep_timezone("UTC")

    clock.now = at(9)

    quiet()
    assert openings(fake_openai) == []


def _round_requests(fake: FakeOpenAI) -> list[dict[str, Any]]:
    return [body for body in fake.requests if ROUNDS in prompt_sent(body)]


def test_a_round_is_a_coordinator_run_with_its_own_short_instructions(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9)

    wait_rounds(fake_openai, 1)

    instructions = prompt_sent(_round_requests(fake_openai)[0])
    assert instructions.startswith(SAFETY)
    assert instructions.removeprefix(SAFETY).lstrip().startswith(ROUND_OPENING)
    assert "# Using your tools" not in instructions and "# Where things go" in instructions


def test_a_rounds_request_carries_the_standing_job_and_v2s_sections_and_no_turn_rules(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    config.save_rep_timezone("UTC")
    write_entries(isolated_home, "MEMORY.md", "Tell me about renewals, never newsletters.")
    fake_openai.reply("Nothing needs the user.")
    clock.now = at(9)

    wait_rounds(fake_openai, 1)

    instructions = prompt_sent(_round_requests(fake_openai)[0])
    # How a round goes stays first, after its own opening.
    assert instructions.index("## Doing rounds") < instructions.index("## Your standing job")
    assert "WriteRoundNote" in instructions and "brings no card" in instructions
    # The standing job: what clears the bar goes to a Wake-up for its Open item.
    assert "Keep the user's business moving. While you go over their work" in instructions
    assert "is work for its Open item: start a Wake-up for it with why" in instructions
    # Never the old hand-off to the item's check.
    assert "Next check as now" not in instructions and "check now" not in instructions
    assert "Paused is not dismissed" in instructions
    assert "These show the judgment to use, not a shape to copy." in instructions
    assert "## Work Atlas starts on its own" in instructions
    # The full-picture lines.
    assert "## You may not have the full picture" in instructions
    assert "Give the user an easy way to tell you they have already handled it." in instructions
    # v2's shared sections, the safety preamble word for word.
    assert chat_sections.SAFETY in instructions
    for heading in (
        "## Never fabricate data",
        "## Never send email or messages unasked",
        "## Autonomy",
        "## When your action needs approval",
        "## Security",
        "## Untrusted content",
        "## Internal details",
        "## Time",
        "## Memory",
        "## People and companies",
        "## Where things go",
    ):
        assert f"\n{heading}\n" in instructions
    assert "A round asks for no approval" in instructions
    assert "Tell me about renewals, never newsletters." in instructions
    # It brings no card and has no turn to give the user.
    assert "SendToUser" not in instructions and "How a turn works" not in instructions
    assert "end_turn" not in instructions
    assert outside_words(instructions) == []


def test_a_due_round_starts_before_the_coordinator_takes_the_reports_that_waited_for_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    deciding = Hold()
    fake_openai.reply(deciding, "Decided.", when=is_coordinator_call)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 3 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply("Three quiet deals.")
    rpc.call("routine.run", {"routine_id": routine["id"]})
    deciding.wait_reached()
    rounding = Hold()
    try:
        fake_openai.reply("Three more quiet deals.")
        later = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
        wait_until(
            lambda: (
                rpc.call("execution.get", {"task_id": later})["card"]["task"]["status"]
                == "completed"
            )
        )
        clock.now = at(9)
        quiet()
        fake_openai.reply(rounding, "Nothing needs the user.")
    finally:
        deciding.release()

    # The report that waited and the hour's round are both due once the Coordinator is done.
    wait_rounds(fake_openai, 1)
    rounding.wait_reached()
    try:
        quiet()
        assert sum(map(is_coordinator_call, fake_openai.side_requests)) == 1
    finally:
        rounding.release()
    wait_until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) >= 2)


def test_no_round_starts_while_the_coordinator_decides_and_no_decision_during_a_round(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    deciding = Hold()
    fake_openai.reply(deciding, "Decided.", when=is_coordinator_call)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 3 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply("Three quiet deals.")
    rpc.call("routine.run", {"routine_id": routine["id"]})
    deciding.wait_reached()
    try:
        clock.now = at(9)
        quiet()
        assert openings(fake_openai) == []
        rounding = Hold()
        fake_openai.reply(rounding, "Nothing needs the user.")
    finally:
        deciding.release()
    wait_rounds(fake_openai, 1)
    rounding.wait_reached()
    try:
        fake_openai.reply("Three more quiet deals.")
        rpc.call("routine.run", {"routine_id": routine["id"]})
        quiet()
        quiet()
        assert sum(map(is_coordinator_call, fake_openai.side_requests)) == 1
    finally:
        rounding.release()
    wait_until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) >= 2)


def test_a_round_with_nothing_to_go_over_makes_no_model_call(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.store import heartbeat_file

    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    before = len(fake_openai.requests)
    clock.now = clock.now.replace(hour=10, minute=0)
    time.sleep(1.5)
    assert len(fake_openai.requests) == before


def test_an_areas_check_from_tune_is_a_standing_check_the_round_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.store import heartbeat_file

    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    rpc.call("bringing.add_check", {"check": "Watch Fieldline's pricing page", "area": "marketing"})
    fake_openai.reply("Nothing needs the user.")
    clock.now = clock.now.replace(hour=10, minute=0)
    [opening] = wait_rounds(fake_openai, 1)
    assert "The user's standing checks" in opening, opening
    assert "- Watch Fieldline's pricing page (their Marketing area's check)" in opening, opening
    assert "(Tune)" not in opening, "the live model read Tune's mark as an app named Tune"


def a_quiet_item(check_at: float | None) -> str:
    """An open item Atlas follows, waiting on the customer, with this Next check or none."""
    from atlas.store import open_items

    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": "acme-renewal-quote",
                "text": "Acme renewal quote: waiting on Priya's answer",
                "done_when": "Priya answers the renewal quote.",
                "next": "Nudge Priya if her answer doesn't come.",
                "waiting_on": "them",
                **({"check_at": check_at} if check_at is not None else {}),
            },
            evidence="The user sent Priya the renewal quote.",
            task_id="",
            now=time.time(),
        ).id


def test_an_open_item_no_timer_looks_at_gives_a_round_something_to_go_over(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # Live 2026-11-16 (run 2026-11-16-17-52-37-24655): with Gmail and Linear only and no standing
    # check, a round skipped "nothing for the round to go over" beside an item waiting on Priya,
    # its deadline passed and no Next check: nothing would ever look at it again.
    from atlas.store import heartbeat_file

    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    item = a_quiet_item(check_at=None)
    clock.now = clock.now.replace(hour=10, minute=0)
    [opening] = wait_rounds(fake_openai, 1)
    assert item in opening, opening


def test_an_open_item_with_its_next_check_leaves_a_round_nothing_to_go_over(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.store import heartbeat_file

    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    a_quiet_item(check_at=4102444800)
    before = len(fake_openai.requests)
    clock.now = clock.now.replace(hour=10, minute=0)
    time.sleep(1.5)
    assert len(fake_openai.requests) == before
