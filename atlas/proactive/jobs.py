"""Job kinds: what a job of each kind runs, the longest a run of it may take, and how long its job
stays held once its worker stops renewing the lease; a kind with a job of its own for each thing
it follows is a `RowJobKind`."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta

from atlas.connections.reach import Using

# What a run did, in counts ("people": 12), recorded as its summary.
type Counts = Mapping[str, int]


@dataclass(frozen=True)
class JobKind:
    """One kind of job. `run` is handed the profile's database, providers and clock and returns
    its counts; raising fails the run, and it must let cancellation through. The worker renews
    `lease` every third of it up to `longest_run`, then cancels the run. `every`, when given, says
    how often the job runs (the user's config.yaml); None keeps its row's."""

    run: Callable[[Using], Awaitable[Counts]]
    longest_run: timedelta
    lease: timedelta = timedelta(minutes=15)
    every: Callable[[], timedelta] | None = None


@dataclass(frozen=True)
class RowJobKind:
    """A kind with a job of its own for each thing it follows (an Atlas mailbox purchase), added
    when the thing begins (`atlas.store.jobs.add_job`): `run` is handed its job's id too, which
    names the thing, and says itself when the job runs next (`atlas.store.jobs.run_at`); else as
    JobKind."""

    run: Callable[[Using, str], Awaitable[Counts]]
    longest_run: timedelta
    lease: timedelta = timedelta(minutes=15)
