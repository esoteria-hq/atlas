"""Every run of work Atlas started itself reads LESSONS.md in its first Task note, after the
user's Preferences, as what Atlas noticed and not the user's rules; the user's chat and a
routine's run don't."""

import json
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import bringing, paths
from atlas.config_proactivity import Bringing
from atlas.harness.chat_prompt import REPORT as CHAT_REPORT
from atlas.harness.lessons_note import BAR, CHAT_BALANCED, CHAT_BAR, READING
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.woken_runs import tell
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note
from tests.waits import HANG_GUARD

LESSON = "The user leaves CI failure mail from GitHub alone."
PREFERENCE = "Bring the user anything from Acme at once."
SINCE_DAYS = 16


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


def written(clock: MovableClock) -> None:
    today = clock().date()
    paths.memory_file().write_text(
        f"# MEMORY.md\n## Facts\n## How you sell\n## Preferences\n- {PREFERENCE}\n"
    )
    lessons.edit(
        [
            Add(
                "Bring less or quietly",
                LESSON,
                Evidence(today - timedelta(days=SINCE_DAYS), today, 5, 0, 2, ("ec_1",)),
                "five seen, none acted on",
            )
        ],
        by="review",
        now=clock(),
        forgotten=lambda _: False,
    )


def requests_made(fake_openai: FakeOpenAI, count: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < count:
        assert time.monotonic() < deadline, len(fake_openai.requests)
        time.sleep(0.02)


def test_a_wake_ups_first_task_note_carries_the_lessons_after_the_preferences(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
    clock: MovableClock,
) -> None:
    written(clock)
    since = clock().date() - timedelta(days=SINCE_DAYS)
    ambient(rpc, browser)
    fake_openai.reply("Nothing to tell.")

    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    requests_made(fake_openai, 1)

    first = fake_openai.requests[0]
    sent = json.dumps(first["input"], ensure_ascii=False)
    note = task_note(first)
    assert f"{LESSON} (5 seen, 0 acted on, 2 dismissed, since {since:%b} {since.day})" in note
    assert READING in note
    assert "ec_1" not in sent
    assert sent.index(PREFERENCE) < sent.index(LESSON)
    assert PREFERENCE in prompt_sent(first) and PREFERENCE not in note
    assert "Preferences section of MEMORY.md in your instructions" in READING, (
        "the note says where the Preferences that outrank its lessons are"
    )


def test_a_lesson_past_35_days_is_left_out_of_a_wake_up_while_no_review_has_lapsed_it(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
    clock: MovableClock,
) -> None:
    today = clock().date()
    recruiters = "Recruiter mail: bring it quietly; the user left all five."
    lessons.edit(
        [
            Add("bring_less", LESSON, Evidence(today - timedelta(days=50), today, 5, 0, 0), "x"),
            Add(
                "bring_less",
                recruiters,
                Evidence(today - timedelta(days=50), today - timedelta(days=35), 5, 0, 0),
                "x",
            ),
        ],
        by="review",
        now=clock() - timedelta(days=35),
        forgotten=lambda _: False,
    )
    ambient(rpc, browser)
    fake_openai.reply("Nothing to tell.")

    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    requests_made(fake_openai, 1)

    note = task_note(fake_openai.requests[0])
    assert LESSON in note
    assert "Recruiter mail" not in note, "a line with no fresh evidence for 35 days has lapsed"


def test_the_users_chat_doesnt_carry_the_lessons(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    written(clock)
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "What's on today?")

    sent = json.dumps(fake_openai.requests[0], ensure_ascii=False)
    assert PREFERENCE in sent
    assert LESSON not in sent and READING not in sent


def test_a_routines_run_doesnt_carry_the_lessons(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    written(clock)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday look",
            "instruction": "Tell me what changed in the pipeline.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    fake_openai.reply("Nothing changed.")

    rpc.call("routine.run", {"routine_id": routine})
    requests_made(fake_openai, 1)

    sent = json.dumps(fake_openai.requests[0], ensure_ascii=False)
    assert LESSON not in sent and READING not in sent


def test_a_wake_up_is_told_the_quiet_bar_even_with_no_lesson(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
    clock: MovableClock,
) -> None:
    bringing.save_level("quiet")
    ambient(rpc, browser)
    fake_openai.reply("Nothing to tell.")

    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    requests_made(fake_openai, 1)

    note = task_note(fake_openai.requests[0])
    assert BAR["quiet"] in note
    assert READING in note, "quiet is offered, so the run is told where its reasons rank"
    assert (
        "money or a deal at stake, an Open item with an imminent deadline, something they asked "
        "Atlas to watch, or a decision only they can make that can't wait until they next open "
        "Atlas" in note
    )
    assert "invitations, pitches and notifications included" in note


def test_balanced_tells_neither_a_bar_and_eager_tells_the_chat_its_own_bar(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
    clock: MovableClock,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Nothing to tell.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    requests_made(fake_openai, 1)

    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Quiet morning.")
    rpc.submit(session, "What's on today?")
    bringing.save_level("eager")
    fake_openai.reply("Checked your mail.")
    rpc.submit(session, "Check my latest emails")
    bringing.save_level("balanced")
    fake_openai.reply("Got it.")
    rpc.submit(session, "Thanks")

    wake_note = task_note(fake_openai.requests[0])
    chat_balanced = task_note(fake_openai.requests[1])
    chat_eager = task_note(fake_openai.requests[2])
    chat_back = task_note(fake_openai.requests[3])
    assert READING in wake_note
    assert "A Preference asking for a kind of card outranks any lesson" in READING
    assert "any guess from what the user did before" in READING
    assert not any(line in wake_note for line in BAR.values() if line)
    assert not any(line in chat_balanced for line in (*BAR.values(), *CHAT_BAR.values()) if line)
    assert CHAT_BAR["eager"] in chat_eager
    assert READING not in chat_eager and BAR["eager"] not in chat_eager
    assert CHAT_BALANCED in chat_back


@pytest.mark.parametrize("level", ["eager", "quiet"])
def test_a_users_chat_subagent_report_wake_resurfaces_non_balanced_chat_bar(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    level: Bringing,
) -> None:
    def _is_child(body: dict[str, object]) -> bool:
        return "Your assignment:" in str(prompt_sent(body))

    bringing.save_level(level)
    answered = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Mail lookup",
                "prompt": "Check today's mail",
            },
        )
    )
    fake_openai.reply(tell("Checking your mail now."))
    fake_openai.reply(answered, "Two routine newsletters; nothing urgent.", when=_is_child)
    fake_openai.reply(tell("Nothing urgent in your inbox today."))

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check my emails today")
    answered.release()
    rpc.events_until_complete(session_id=session)

    parent_requests = [req for req in fake_openai.requests if not _is_child(req)]
    first_note = task_note(parent_requests[0])
    wake_note = task_note(parent_requests[-1])
    expected_bar = CHAT_BAR[level]
    assert expected_bar in first_note
    assert expected_bar in wake_note
    assert CHAT_REPORT in wake_note
    assert "child_outcomes" in wake_note

    fake_openai.reply(tell("Anytime."))
    rpc.submit(session, "Thanks")
    ordinary_note = task_note(fake_openai.requests[-1])
    assert expected_bar not in ordinary_note
    assert CHAT_REPORT not in ordinary_note
