"""The Rolodex's hourly reading (.scratch/atlas-memory/spec.md, The Rolodex): a reading takes a
batch at a time, and what is left over, notes or people, is read the next hour, within the day's
spending limit, after which readings stop until the next day."""

from contextlib import closing

from fastapi.testclient import TestClient

from atlas import config
from atlas.store import rolodex_notes
from atlas.store.db import connect
from tests.api.rolodex_hourly_cases import app_options as app_options
from tests.api.rolodex_hourly_cases import at, leave_a_note, mail_from_tom, mail_read
from tests.api.rolodex_hourly_cases import clock as clock
from tests.api.rolodex_readings import (
    ended,
    hosted,
    log_heading,
    mail_from_priya,
    quiet,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail


def test_notes_left_over_from_a_batch_are_read_the_next_hour(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    notes = [leave_a_note(at(10, 5)) for _ in range(31)]
    fake_openai.reply("Applied this batch.")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["completed"])
    with closing(connect()) as database:
        for note in notes[:30]:
            rolodex_notes.settle(
                database, note.id, "applied", why="applied", reading=None, now=at(11).timestamp()
            )
    fake_openai.reply("Applied the last note.")

    clock.now = at(12)

    wait_until(lambda: ended("nightly") == ["completed", "completed"])
    assert notes[-1].id in readings(fake_openai)[-1]


def test_someone_left_beyond_a_full_batch_is_read_the_next_hour(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    # All sent after 10:00, so the 10:00 hour has nothing new and 11:00's is the first reading.
    for n in range(31):
        fake_google.mailbox("dana@example.com").add(
            Mail(
                f"t-{n:02}",
                sender=f"Person {n:02} <p{n:02}@firm{n:02}.com>",
                to="dana@example.com",
                subject="Hello",
                received=int(at(10, 40).timestamp() * 1000) - n * 60_000,
            )
        )
    clock.now = at(10, 41)
    wait_until(lambda: len(to_read()) == 31)
    not_kept = [
        log_heading(f"p{n:02}@firm{n:02}.com: a help desk", kind="not kept") for n in range(30)
    ]
    fake_openai.reply(*not_kept)
    fake_openai.reply("Read thirty.")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["completed"])
    assert "p30@firm30.com" not in readings(fake_openai)[0]

    fake_openai.reply("Read the last one.")
    clock.now = at(12)

    wait_until(lambda: ended("nightly") == ["completed", "completed"])
    assert "### Person 30 <p30@firm30.com>" in readings(fake_openai)[-1]


def test_readings_stop_for_the_day_once_its_limit_is_spent_and_go_on_the_next_day(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    hosted()
    mail_read(rpc, browser, fake_google)
    mail_from_priya(fake_google, at(10, 15))
    fake_openai.reply("Read Priya.")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["completed"])
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = ? WHERE id IN (SELECT task_id FROM rolodex_readings)",
            (config.rolodex_settings().daily_usd,),
        )
        database.commit()
    mail_from_tom(fake_google, at(11, 20))
    clock.now = at(11, 30)
    wait_until(lambda: ("tom@acme.com", None, 0, 0) in to_read())

    clock.now = at(12)
    quiet()
    clock.now = at(21)
    quiet()
    assert len(readings(fake_openai)) == 1

    fake_openai.reply("Read Tom and Priya.")
    clock.now = at(0, day=10)

    wait_until(lambda: ended("nightly") == ["completed", "completed"])
    assert "### Tom Reed <tom@acme.com>" in readings(fake_openai)[-1]
