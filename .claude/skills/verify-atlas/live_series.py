"""The live fixture's mail series (features/proactivity-live.md, The lessons loop):
`podcast-invite`, `recruiter-mail` and `panel-invite` each deliver the series' next email on a
fresh thread from a new sender, and `podcast-followup` has the host of `podcast-<n>` write again
on that thread."""

import importlib
from dataclasses import replace
from datetime import datetime
from email.utils import format_datetime
from typing import Protocol

from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_data import Mail

automated_mail = importlib.import_module("automated_mail")


class Fixture(Protocol):
    google: FakeGoogle
    series: dict[str, int]

    def google_tells_atlas(self, key: str, now: datetime) -> None: ...


def next_of(fixture: Fixture, name: str, address: str, now: datetime) -> dict[str, object]:
    """The series' next email lands in the user's inbox, and Gmail tells Atlas."""
    n = fixture.series.get(name, 0)
    fixture.series[name] = n + 1
    return delivered(fixture, automated_mail.SERIES[name](n), address, now)


def followup(
    fixture: Fixture, n: int, moved: bool, address: str, now: datetime
) -> dict[str, object]:
    """`podcast-followup {"n": <n>, "moved": true}`: the host of `podcast-<n>` writes again on
    that thread (with `moved`, the recording moved a week), and Gmail tells Atlas."""
    return delivered(fixture, automated_mail.podcast_followup(n, moved=moved), address, now)


def delivered(fixture: Fixture, mail: Mail, address: str, now: datetime) -> dict[str, object]:
    """`mail` lands in the user's inbox now, and Gmail tells Atlas."""
    fixture.google.mailbox(address).add(
        replace(mail, to=address, date=format_datetime(now), received=int(now.timestamp() * 1000))
    )
    fixture.google_tells_atlas("mail", now)
    return {"mail": [f"{mail.sender}: {mail.subject}"], "thread": mail.thread_id}
