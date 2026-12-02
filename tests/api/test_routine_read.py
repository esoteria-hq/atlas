"""Reading a routine sentence: the model reads it by the writing-routines skill, its reply held to
a strict shape that routine.read turns into a draft of the four fields (name, instruction,
trigger, end date)."""

from typing import Any, get_args

from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.contracts.routines import EventTrigger, RoutineEventSource
from atlas.harness import routine_reading
from atlas.store.connections import PROVIDER_NAMES
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.side_calls import routine_reading_reply

SENTENCE = "Every Sunday at 6 pm, lay out my week: meetings, deadlines and what's overdue"


def _reading(fake_openai: FakeOpenAI, **fields: Any) -> None:
    fake_openai.reply(
        routine_reading_reply(**fields),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )


def test_the_event_the_model_may_name_is_one_a_trigger_takes() -> None:
    [event, _] = routine_reading.FORMAT.schema["properties"]["event"]["anyOf"]

    assert set(event["properties"]) == set(EventTrigger.model_fields) - {"kind"}
    assert set(event["properties"]["source"]["enum"]) <= set(get_args(RoutineEventSource.__value__))


def test_a_routine_sentence_is_read_as_its_four_fields(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _reading(
        fake_openai,
        name="Week ahead",
        task="Lay out my week: meetings, deadlines and what's overdue",
        schedule="0 18 * * 0",
        schedule_said="Every Sunday at 6 pm",
    )

    read = rpc.call("routine.read", {"sentence": SENTENCE})

    [request] = fake_openai.side_requests[-1:]
    assert request["text"]["format"]["name"] == "routine_reading"
    assert (read["name"], read["schedule_said"]) == ("Week ahead", "Every Sunday at 6 pm")
    assert read["task"] == "Lay out my week: meetings, deadlines and what's overdue"
    assert read["trigger"] == {
        "kind": "schedule",
        "cron": "0 18 * * 0",
        "timezone": None,
        "watches": [],
        "research_poll_seconds": 900,
    }
    assert read["ends_at"] is None
    assert read["problem"] is None


def test_a_watch_reads_the_pages_it_compares_and_its_end_date(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _reading(
        fake_openai,
        name="Acme pricing",
        task="Tell me when Acme's pricing changes",
        schedule="0 * * * *",
        watch_pages=["https://acme.com/pricing"],
        ends_at="2031-01-31T18:00",
    )

    read = rpc.call("routine.read", {"sentence": "Watch acme.com/pricing hourly until January"})

    assert read["trigger"]["watches"] == [{"kind": "page", "url": "https://acme.com/pricing"}]
    assert read["ends_at"] is not None and read["ends_at"] > clock().timestamp()


def test_a_watch_of_a_topic_across_the_web_reads_what_to_search_for(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _reading(
        fake_openai,
        name="Acme funding",
        task="Tell me when Acme Robotics raises money",
        schedule="0 9 * * *",
        watch_web={
            "query": "Acme Robotics funding round",
            "looking_for": "A new funding round",
            "domains": [],
        },
    )

    read = rpc.call("routine.read", {"sentence": "Tell me when Acme Robotics raises money"})

    assert read["trigger"]["watches"] == [
        {
            "kind": "web",
            "query": "Acme Robotics funding round",
            "looking_for": "A new funding round",
            "domains": [],
        }
    ]
    [request] = fake_openai.side_requests[-1:]
    schema = request["text"]["format"]["schema"]["properties"]["watch_web"]
    assert {"type": "null"} in schema["anyOf"]


def test_a_sentence_that_starts_on_a_change_is_read_as_an_app_event(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _reading(
        fake_openai,
        name="Deal replies",
        task="Summarise each new reply in the deal channel",
        schedule_said="On a source change",
        event={
            "source": "slack.thread",
            "connection_id": "slack-1",
            "resource": "C0DEAL",
            "event_kinds": [],
            "sent_by": [],
            "about": None,
        },
    )

    read = rpc.call("routine.read", {"sentence": "When someone posts in #deal, summarise it"})

    assert read["trigger"] == {
        "kind": "event",
        "source": "slack.thread",
        "connection_id": "slack-1",
        "resource": "C0DEAL",
        "event_kinds": [],
        "sent_by": [],
        "about": None,
    }


def test_a_sentence_naming_who_and_what_narrows_an_email_routine(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _reading(
        fake_openai,
        name="Field visit replies",
        task="Summarise Kofi's replies about the field visit dates",
        schedule_said="On a source change",
        event={
            "source": "mail.changed",
            "connection_id": "google-1",
            "resource": None,
            "event_kinds": [],
            "sent_by": ["Kofi", "acme.com"],
            "about": "Replies about the field visit dates",
        },
    )

    read = rpc.call(
        "routine.read",
        {"sentence": "Summarise emails from Kofi or acme.com about the field visit dates"},
    )

    assert read["trigger"]["sent_by"] == ["Kofi", "acme.com"]
    assert read["trigger"]["about"] == "Replies about the field visit dates"


def test_a_sentence_with_no_timing_asks_when(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _reading(fake_openai, name="Deals", task="Look at my deals")

    read = rpc.call("routine.read", {"sentence": "Look at my deals"})

    assert read["trigger"] is None
    assert read["problem"] == "Say when this routine should run."


GMAIL_SENTENCE = "Every weekday at 9am, list the unread emails in my Gmail inbox"


def test_a_routine_needing_an_app_not_connected_always_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The reader names what the work needs but misses that it isn't connected: code catches it.
    _reading(
        fake_openai,
        name="Unread inbox",
        schedule="0 9 * * 1-5",
        schedule_said="Every weekday at 9am",
        needs=["google"],
    )

    read = rpc.call("routine.read", {"sentence": GMAIL_SENTENCE})

    assert read["problem"] is not None
    assert "Google isn't connected" in read["problem"]


def test_a_routine_needing_email_with_none_connected_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _reading(fake_openai, name="Unread", schedule="0 9 * * 1-5", needs=["email"])

    read = rpc.call("routine.read", {"sentence": "Every weekday at 9am, list my unread emails"})

    assert read["problem"] is not None
    assert "email" in read["problem"]


def test_a_routine_whose_app_is_connected_reads_with_no_problem(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    _reading(fake_openai, name="Unread", schedule="0 9 * * 1-5", needs=["google", "email"])

    read = rpc.call("routine.read", {"sentence": GMAIL_SENTENCE})

    assert read["problem"] is None


def test_what_a_routine_may_need_is_every_app_atlas_connects_to() -> None:
    needs = routine_reading.FORMAT.schema["properties"]["needs"]["items"]["enum"]

    assert set(PROVIDER_NAMES) <= set(needs)


def test_the_sentence_is_read_by_the_writing_routines_skill(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _reading(fake_openai, name="Week ahead", schedule="0 18 * * 0", schedule_said="Sundays at 6")

    rpc.call("routine.read", {"sentence": SENTENCE})

    instructions = prompt_sent(fake_openai.side_requests[-1])
    assert instructions.startswith(routine_reading.INSTRUCTIONS)
    skill = (paths.bundled_skills_dir() / "writing-routines" / "SKILL.md").read_text()
    assert skill.split("---\n", 2)[2].strip() in instructions
