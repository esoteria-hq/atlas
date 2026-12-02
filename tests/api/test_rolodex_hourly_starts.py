"""The Rolodex's hourly reading (.scratch/atlas-memory/spec.md, The Rolodex): at the top of each
hour on the user's clock, a reading starts only when something is new since the last one, mail or
meetings from someone or a Rolodex note, and not even at the reading time when nothing is."""

from fastapi.testclient import TestClient

from atlas.store.rolodex_pages import read
from tests.api.rolodex_hourly_cases import WRITE_PRIYA, at, leave_a_note, mail_read
from tests.api.rolodex_hourly_cases import app_options as app_options
from tests.api.rolodex_hourly_cases import clock as clock
from tests.api.rolodex_readings import (
    READ_PRIYA,
    ended,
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


def test_an_email_at_ten_fifteen_is_on_the_persons_page_after_the_eleven_oclock_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    mail_from_priya(fake_google, at(10, 15))
    clock.now = at(10, 16)
    wait_until(lambda: to_read() == [("priya@northwind.com", None, 0, 0)])
    quiet()
    assert ended("nightly") == []  # the 10:00 hour had nothing new when it began

    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(WRITE_PRIYA)
    fake_openai.reply("Read Priya.")
    clock.now = at(11)

    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])
    (hour,) = readings(fake_openai)
    assert "This hour's reading, 2026-10-09 11:00" in hour
    assert "### Priya Shah <priya@northwind.com>, last in touch 2026-10-09" in hour
    assert "Asked for pricing." in read("people/priya-shah.md").text  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    assert ended("nightly") == ["completed"]


def test_an_hour_with_nothing_new_starts_no_reading_not_even_at_the_reading_time(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    mail_from_priya(fake_google, at(10, 15))
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(WRITE_PRIYA)
    fake_openai.reply("Read Priya.")
    clock.now = at(11)
    wait_until(lambda: ended("nightly") == ["completed"])

    for hour in (12, 13, 21, 22):
        clock.now = at(hour)
        quiet()

    assert len(readings(fake_openai)) == 1
    assert ended("nightly") == ["completed"]


def test_a_rolodex_note_left_in_the_hour_starts_the_next_hours_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_read(rpc, browser, fake_google)
    clock.now = at(10, 5)
    note = leave_a_note(at(10, 5))
    quiet()
    assert ended("nightly") == []

    fake_openai.reply("Applied the note.")
    clock.now = at(11)

    wait_until(lambda: ended("nightly") == ["completed"])
    (hour,) = readings(fake_openai)
    assert note.id in hour and "This hour's reading" in hour
