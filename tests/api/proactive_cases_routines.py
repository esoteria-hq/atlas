"""What the routines-and-briefs proof tables share: the clock they start at, the user's and the
watched mailbox's addresses, which request is a routine's run, wall-clock times in a zone and
a row's param."""

from contextlib import closing
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas.store import runs
from atlas.store.db import connect
from tests.api.rpc import Json
from tests.fakes.fake_openai import prompt_sent

# The clock every case starts at: Friday 2026-10-09, 15:00 UTC.
START = datetime(2026, 10, 9, 15, tzinfo=UTC)
ME = "sam@acme.com"
# The mailbox an email routine watches, bound to Gmail's push (`gmail_account`).
WATCHED = "rep@acme.com"  # allow-word: rep - the address routine_filter_cases binds


def is_routine_run(body: Json) -> bool:
    return "# This routine" in prompt_sent(body)


def local(zone: str, *moment: int) -> float:
    """A wall-clock time in `zone`, as the instant it names."""
    year, month, day, *rest = moment
    return datetime(year, month, day, *rest, tzinfo=ZoneInfo(zone)).timestamp()


def param(row: Any) -> Any:
    marks = [pytest.mark.xfail(strict=True, reason=row.xfail)] if row.xfail else []
    return pytest.param(row, id=row.id, marks=marks)


def routine_runs() -> int:
    with closing(connect()) as database:
        return len({run.task_id for run in runs.recent(database, toolset="routine", limit=200)})
