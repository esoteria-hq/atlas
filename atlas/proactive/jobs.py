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
    """One kind of job. `run` is handed the profile's database, providers and clock (no Stop, no
    tool step) and returns its counts; raising fails the run. `longest_run` is how long a run of
    it may honestly take, which every kind states and explains: the worker renews the job's
    `lease` every third of it while the run goes on, up to `longest_run`, when it cancels the run
    and records it cut off. The lease runs out only when the worker stopped renewing (a crash),
    and only then may another worker take the job; a run whose job another worker took is
    cancelled too. A worker stopping cancels its run, so `run` must let cancellation through.
    `every`, when given, says how often the job runs (the rep's config.yaml), asked at every
    look; None keeps its row's."""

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
