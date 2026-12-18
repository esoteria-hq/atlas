"""What the Rolodex readings' tests share."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from atlas.api import rolodex_reading
from atlas.store import rolodex_held
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.lifecycles import TASKS
from tests.api.loop_passes import Passes, engine_passes
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ROLE = "# Keeping the Rolodex"
CHECK_ROLE = "# Checking a Rolodex reading"
HELD = "held"
_FINISHED = TASKS.group("finished")


def hosted() -> None:
    """A profile the gateway serves, whose readings have the default limits: $100 for the first
    fill, $5 a day. A self-hosted Atlas's have none."""
    config.save_line("profile", "dana")


def connect_crm(address: str, at: float = 1.0) -> None:
    """The user's Attio, connected at `at`: a CRM, which a first fill reads back itself."""
    with closing(connect()) as database:
        save_connection(database, provider="attio", address=address, name="", scopes=(), now=at)
        database.commit()


DANA = "attio dana@example.com"
DONE_WHAT = f"{DANA}: done, back to 2023-10-09"


def readings(fake: FakeOpenAI) -> list[str]:
    """Each reading's first message, in the order they began."""
    return [
        str(conversation(body)[0]["content"])
        for body in fake.requests
        if ROLE in prompt_sent(body)
        and not any(part.get("type") == "function_call_output" for part in body["input"])
    ]


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def quiet() -> None:
    time.sleep(0.7)


def ended(kind: str) -> list[str]:
    """How each reading of `kind` stands, oldest first: its task's status, but `held` for one that
    ended while its changes wait for its check (`api.rolodex_checks`), so a test waiting for it to
    end waits until what it wrote is in the Rolodex."""
    held = set(rolodex_held.readings())
    with closing(connect()) as database:
        return [
            HELD if task in held and status in _FINISHED else status
            for task, status in database.execute(
                "SELECT t.id, t.status FROM rolodex_readings r JOIN tasks t ON t.id = r.task_id"
                " WHERE r.kind = ? ORDER BY r.started_at",
                (kind,),
            )
        ]


def log_heading(what: str, kind: str = "first fill") -> ToolCall:
    return ToolCall("UpdateRolodex", {"action": "log", "kind": kind, "what": what})


PRIYA_PAGE = (
    "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\nupdated: 2026-10-09\n"
    "---\n\n# Priya Shah\n\nAsked for pricing.\n\nUncertainties: none.\n"
)


def mail_from_priya(
    fake_google: FakeGoogle, at: datetime = datetime(2026, 10, 7, 9, 0, tzinfo=UTC)
) -> None:
    received = at.timestamp()
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-pricing",
            sender="Priya Shah <priya@northwind.com>",
            to="dana@example.com",
            subject="Pricing",
            received=int(received * 1000),
        )
    )


def looked_at_least(when: datetime) -> bool:
    """Whether every source's last look at its mail and meetings was at `when` or later."""
    with closing(connect()) as database:
        (least,) = database.execute("SELECT min(looked_at) FROM rolodex_envelope_reads").fetchone()
        return least is not None and least >= when.timestamp()


def looked(passes: Passes, holds: Callable[[], bool]) -> None:
    """Until `holds` and the envelope reader's pass that made it hold has ended. A look saves what
    it found before it sets, from the clock, when mail may next be read; a clock moved between the
    two puts that next look past the moved clock, where a test leaves it."""
    wait_until(holds)
    passes.wait()


class DocumentChecks:
    """Hours for which `RolodexReadings._documents_changed_since` has finished, so a test can wait
    for an hour's document-change check to finish before editing a file or advancing the clock."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._done: set[float] = set()
        original = rolodex_reading.RolodexReadings._documents_changed_since  # pyright: ignore[reportPrivateUsage] - wait for the hourly document-change check to finish

        async def checked(
            readings_tick: rolodex_reading.RolodexReadings, devices: Any, since: float
        ) -> None:
            hour = readings_tick._documents_asked  # pyright: ignore[reportPrivateUsage] - matches the hour recorded by _ask_documents_changed
            try:
                await original(readings_tick, devices, since)
            finally:
                self._done.add(hour)

        monkeypatch.setattr(rolodex_reading.RolodexReadings, "_documents_changed_since", checked)

    def wait_for(self, when: datetime, fake: FakeOpenAI) -> None:
        hour = when.replace(minute=0, second=0, microsecond=0).timestamp()
        wait_until(lambda: hour in self._done)
        engine_passes(fake)


def document_checks(monkeypatch: pytest.MonkeyPatch) -> DocumentChecks:
    return DocumentChecks(monkeypatch)


def to_read() -> list[tuple[Any, ...]]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT address, outcome, tries, given_to IS NOT NULL FROM rolodex_to_read"
        ).fetchall()


READ_PRIYA = ToolCall("ReadEmailThread", {"thread_id": "t-pricing", "account": "dana@example.com"})
