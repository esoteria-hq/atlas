"""The rep's time over /ws: the prompt's start date and the [Now: …] line in the rep's time zone."""

from datetime import UTC, datetime

from atlas import config
from atlas.harness.task_context import TASK_CONTEXT_MARKER
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent


def test_the_session_start_date_is_the_rep_date_in_their_timezone(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Hello")
    clock.now = datetime(2026, 10, 10, 2, 0, tzinfo=UTC)
    config.save_rep_timezone("America/Los_Angeles")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # First in the chat's session context.
    assert (
        "\nConversation started: Friday, October 09, 2026 "
        "(America/Los_Angeles, PDT, UTC-07:00).\n\n"
    ) in prompt_sent(fake_openai.requests[0]).split(TASK_CONTEXT_MARKER)[0]


def test_without_a_saved_timezone_the_start_date_is_utc_and_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    # First in the chat's session context.
    assert (
        "\nConversation started: Friday, October 09, 2026 "
        "(UTC; the user's timezone is unknown).\n\n"
    ) in prompt_sent(fake_openai.requests[0]).split(TASK_CONTEXT_MARKER)[0]


def test_each_message_sent_to_openai_ends_with_the_rep_time_and_later_runs_resend_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Hello")
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    config.save_rep_timezone("America/New_York")
    rpc.submit(session_id, "Hi")
    clock.now = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
    config.save_rep_timezone("Europe/Stockholm")

    rpc.submit(session_id, "And Acme?")

    first, second = fake_openai.requests
    sent_hi = "Hi\n\n[Now: Friday, October 09, 2026, 11:00 (America/New_York, EDT, UTC-04:00)]"
    assert conversation(first)[-1]["content"] == sent_hi
    assert [item["content"] for item in conversation(second)] == [
        sent_hi,
        "Hello",
        "And Acme?\n\n[Now: Monday, October 12, 2026, 11:30 (Europe/Stockholm, CEST, UTC+02:00)]",
    ]
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [m["text"] for m in history] == ["Hi", "Hello", "And Acme?", "Acme renews in March."]


def test_the_history_the_rep_sees_has_no_now_line_while_openai_gets_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    session_id = rpc.call("session.create")["session_id"]
    config.save_rep_timezone("America/New_York")

    rpc.submit(session_id, "Hi")
    history = rpc.call("session.history", {"session_id": session_id})["messages"]

    assert conversation(fake_openai.requests[0])[-1]["content"] == (
        "Hi\n\n[Now: Friday, October 09, 2026, 11:00 (America/New_York, EDT, UTC-04:00)]"
    )
    assert [(m["role"], m["text"]) for m in history] == [("rep", "Hi"), ("atlas", "Hello")]


def test_without_a_saved_timezone_the_time_is_utc_and_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert conversation(fake_openai.requests[0])[-1]["content"] == (
        "Hi\n\n[Now: Friday, October 09, 2026, 15:00 (UTC; the user's timezone is unknown)]"
    )


def test_the_now_line_names_the_calendars_zone_when_it_keeps_another_clock(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    config.save_rep_timezone("America/New_York")
    config.save_calendar_timezone("America/Los_Angeles")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert conversation(fake_openai.requests[0])[-1]["content"] == (
        "Hi\n\n[Now: Friday, October 09, 2026, 11:00 (America/New_York, EDT, UTC-04:00); the"
        " user's calendar is set to another zone, where it is Friday, October 09, 2026, 08:00"
        " (America/Los_Angeles, PDT, UTC-07:00)]"
    )


def test_a_calendar_keeping_the_computers_clock_adds_nothing_to_the_now_line(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    config.save_rep_timezone("America/New_York")
    # Another name for the same clock all year.
    config.save_calendar_timezone("America/Detroit")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert conversation(fake_openai.requests[0])[-1]["content"] == (
        "Hi\n\n[Now: Friday, October 09, 2026, 11:00 (America/New_York, EDT, UTC-04:00)]"
    )
