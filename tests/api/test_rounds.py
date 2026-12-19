"""Rounds: Atlas's regular look over everything the user has going on, hourly through the user's
own day."""

import time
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
from tests.api.loop_passes import engine_acted
from tests.api.memory_calls import write_entries
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.outside_words import outside_words
from tests.waits import until


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")
    paths.config_file().write_text(
        "proactivity:\n  rounds:\n    day_start_hour: 8\n    day_end_hour: 20\n"
    )


ROUNDS = "# Doing rounds"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def openings(fake: FakeOpenAI) -> list[str]:
    return [
        str(conversation(body)[0]["content"])
        for body in fake.requests
        if ROUNDS in prompt_sent(body)
        and not any(part.get("type") == "function_call_output" for part in body["input"])
    ]


def wait_rounds(fake: FakeOpenAI, count: int) -> list[str]:
    until(lambda: len(openings(fake)) >= count)
    return openings(fake)


def test_rounds_run_hourly_through_the_reps_own_day_and_follow_them_abroad(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    engine_acted(fake_openai)
    assert openings(fake_openai) == []

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(12)
    wait_rounds(fake_openai, 1)
    clock.now = at(12, 40)
    engine_acted(fake_openai)
    assert len(openings(fake_openai)) == 1

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(13)
    wait_rounds(fake_openai, 2)
    config.save_rep_timezone("Europe/London")
    engine_acted(fake_openai)
    assert len(openings(fake_openai)) == 2

    fake_openai.reply("Nothing needs the user.")
    clock.now = at(14)
    opening = wait_rounds(fake_openai, 3)[2]
    assert "Not a message from the user" in opening.split("\n")[0]
    clock.now = at(19)
    engine_acted(fake_openai)
    clock.now = at(23, 30)
    engine_acted(fake_openai)
    assert len(openings(fake_openai)) == 3


def test_a_round_atlas_could_not_do_is_not_replayed(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(15, 20)

    wait_rounds(fake_openai, 1)
    engine_acted(fake_openai)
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
        engine_acted(fake_openai)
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
        until(lambda: any(t["status"] == "waiting" for t in rpc.call("task.list")["tasks"]))
        clock.now = at(10, 5)
        engine_acted(fake_openai)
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
    until(lambda: not _running(rpc))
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
    engine_acted(fake_openai)
    assert openings(fake_openai) == []

    clock.now = at(8, 30)
    hold.wait_reached()
    try:
        engine_acted(fake_openai)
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
        engine_acted(fake_openai)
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
    from atlas.integrations import google_event_bindings

    config.save_rep_timezone("UTC")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    google_event_bindings.save(
        "a" * 32,
        google_event_bindings.Binding(
            account, "calendar", ("primary",), 1, callback_url="https://atlas.example/cal"
        ),
    )
    google_event_bindings.save(
        "b" * 32,
        google_event_bindings.Binding(
            account,
            "drive",
            (google_event_bindings.WHOLE_DRIVE,),
            1,
            callback_url="https://atlas.example/drv",
        ),
    )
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
    assert account not in first and "Gmail" not in first
    assert "iMessage" not in first
    assert "iMessage" in second and "Notes" in second
    assert "Watch for any charge over $100" in first
    assert "StartWakeUp" in first and "Next check now" not in first
    assert "This is the first round" in first


def test_a_round_goes_over_untold_apps_when_push_is_not_set_up(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from atlas.integrations import slack_events
    from atlas.store import connections, heartbeat_file

    heartbeat_file.forget()
    config.save_rep_timezone("UTC")
    google_id = connect_google(rpc, browser, fake_google, "user@acme.com")
    with closing(connect()) as database:
        slack_id = connections.save_connection(
            database,
            provider="slack",
            address="acme-slack",
            name="Acme Slack",
            scopes=(),
            now=clock().timestamp(),
        ).id
        linear_id = connections.save_connection(
            database,
            provider="linear",
            address="acme-linear",
            name="Acme Linear",
            scopes=(),
            now=clock().timestamp(),
        ).id
        github_id = connections.save_connection(
            database,
            provider="github",
            address="acme-gh",
            name="Acme GitHub",
            scopes=(),
            now=clock().timestamp(),
        ).id

    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    [first] = wait_rounds(fake_openai, 1)

    assert google_id in first
    assert "  - Calendar:" in first
    assert "  - Drive:" in first
    assert "  - Gmail:" not in first
    assert slack_id in first and "  - Messages:" in first
    assert linear_id in first and "  - Issues:" in first
    assert github_id in first and "  - Repositories:" in first

    slack_events.save(
        "c" * 32,
        slack_events.Binding(slack_id, "T01234567", ("C01234567",), 1, "s" * 20, "U01234567"),
    )
    clock.now = at(10)
    second = wait_rounds(fake_openai, 2)[1]

    assert slack_id not in second
    assert linear_id in second
    assert github_id in second


def test_the_last_rounds_note_reaches_the_next_round(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    note = "Went over Gmail; the Acme reply is still owed, its check runs tomorrow."
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": note}))
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(9)
    wait_rounds(fake_openai, 1)
    until(lambda: len(fake_openai.requests) >= 1 and not _running(rpc))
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
    until(lambda: len(fake_openai.requests) >= 2 and not _running(rpc))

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

    engine_acted(fake_openai)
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
    assert instructions.index("## Doing rounds") < instructions.index("## Your standing job")
    assert "WriteRoundNote" in instructions and "brings no card" in instructions
    assert "Keep the user's work and personal life moving. While you go over their work" in (
        instructions
    )
    assert "One issue gets at most one card" in instructions
    assert "is work for a Wake-up: start a Wake-up with why" in instructions
    assert "Next check as now" not in instructions and "check now" not in instructions
    assert "Paused is not dismissed" in instructions
    assert "These show the judgment to use, not a shape to copy." in instructions
    assert "## Work Atlas starts on its own" in instructions
    assert "## You may not have the full picture" in instructions
    assert "Give the user an easy way to tell you they have already handled it." in instructions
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
        until(
            lambda: (
                rpc.call("execution.get", {"task_id": later})["card"]["task"]["status"]
                == "completed"
            )
        )
        clock.now = at(9)
        engine_acted(fake_openai)
        fake_openai.reply(rounding, "Nothing needs the user.")
    finally:
        deciding.release()

    wait_rounds(fake_openai, 1)
    rounding.wait_reached()
    try:
        engine_acted(fake_openai)
        assert sum(map(is_coordinator_call, fake_openai.side_requests)) == 1
    finally:
        rounding.release()
    until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) >= 2)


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
        engine_acted(fake_openai)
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
        engine_acted(fake_openai)
        engine_acted(fake_openai)
        assert sum(map(is_coordinator_call, fake_openai.side_requests)) == 1
    finally:
        rounding.release()
    until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) >= 2)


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
    said = "- Watch Fieldline's pricing page (their Marketing area's check: area \"marketing\")"
    assert said in opening, opening
    assert "(Tune)" not in opening, "the live model read Tune's mark as an app named Tune"


def a_quiet_item(check_at: float | None) -> str:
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


def test_round_lists_online_mac_connectors_and_records_last_looked(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.store import heartbeat_file, last_looked

    config.save_rep_timezone("UTC")
    heartbeat_file.forget()
    fake_openai.reply(ToolCall("ListIMessageConversations", {"limit": 5}))
    fake_openai.reply(
        ToolCall(
            "WriteRoundNote",
            {
                "note": "Checked Mac connectors.",
                "apps": [
                    {"connection_id": "device:mac-1", "product": "iMessage"},
                    {"connection_id": "device:mac-1", "product": "Obsidian"},
                ],
            },
        )
    )
    fake_openai.reply("Noted.")

    with mac_on_the_line(client, "imessage", "apple_notes", "obsidian", device_id="mac-1") as mac:
        clock.now = at(10)
        [opening] = wait_rounds(fake_openai, 1)
        assert "connection_id device:mac-1" in opening
        assert "  - iMessage:" in opening
        assert "  - Notes:" in opening
        assert "  - Obsidian:" in opening
        ask = mac.next_ask()
        assert ask["method"] == "imessage.chats"
        mac.answer(ask, {"chats": [], "more": False})
        until(lambda: ("device:mac-1", "iMessage") in _last_looked_keys())
    with closing(connect()) as database:
        looks = last_looked.every(database)
    assert looks[("device:mac-1", "iMessage")].round_at is not None
    assert ("device:mac-1", "Obsidian") not in looks


def _last_looked_keys() -> set[tuple[str, str]]:
    from atlas.store import last_looked

    with closing(connect()) as database:
        return set(last_looked.every(database))


def test_rolodex_reading_and_imessage_search_support_recent_conversation_listing() -> None:
    import asyncio
    import json

    from atlas.memory.store import MemoryStore
    from atlas.tools.imessage import imessage_search
    from atlas.tools.registry import ToolContext
    from atlas.tools.toolsets import ROLODEX_READING

    assert "ListIMessageConversations" in ROLODEX_READING
    assert "ReadIMessageActivity" in ROLODEX_READING
    with closing(connect()) as database:
        context = ToolContext("s-imsg", MemoryStore(), database)
        result = json.loads(asyncio.run(imessage_search({}, context)))
    assert "ListIMessageConversations" in result["error"]
