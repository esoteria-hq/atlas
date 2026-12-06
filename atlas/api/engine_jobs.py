"""The jobs the engine (`atlas serve`) runs itself, beside `atlas worker`'s.

See docs/adr/2026-10-12-the-engine-runs-the-link-purchases-job.md."""

from collections.abc import Callable
from datetime import timedelta

from atlas.api import offer_replies
from atlas.api.background_loops import passed
from atlas.api.engine_clock import GLANCE, EngineClock
from atlas.approvals import link_purchases, mailbox_ends
from atlas.connections.reach import Using
from atlas.proactive.jobs import Counts, JobKind, RowJobKind
from atlas.proactive.worker import Worker
from atlas.side_model import SideModel
from atlas.store import atlas_mailboxes, offers, purchases
from atlas.store.approvals import Card

_LEASE = timedelta(minutes=5)
_PURCHASES_LONGEST_RUN = timedelta(minutes=30)
_OFFERS_LONGEST_RUN = timedelta(minutes=10)
_MAILBOXES_LONGEST_RUN = timedelta(minutes=10)
# Seconds without a run ended or a look finished after which the engine's jobs read stalled on
# /health: past the longest any of their runs may take, when the worker cuts it off.
LOOK_STALLS_AFTER = (
    max(_PURCHASES_LONGEST_RUN, _OFFERS_LONGEST_RUN, _MAILBOXES_LONGEST_RUN).total_seconds()
    + 5 * 60
)


class EngineJobs:
    """The engine's jobs, to be looked for every `look_every` seconds while it runs: `published`
    hears of a card that changed, `proposed` of a new one; `model` reads offer replies (None: they
    wait for one)."""

    def __init__(
        self,
        using: Using,
        published: Callable[[Card], None],
        proposed: Callable[[Card], None],
        *,
        model: SideModel | None,
        look_every: float,
        sweep: Callable[[], None] = lambda: None,
    ) -> None:
        async def follow_purchases(running: Using) -> Counts:
            return await link_purchases.follow(running, published)

        async def follow_offers(running: Using) -> Counts:
            return await offer_replies.follow(running, model, proposed)

        async def follow_mailboxes(running: Using, job_id: str) -> Counts:
            return await mailbox_ends.follow(running, job_id, proposed, published)

        self._using = using
        self.look_every = look_every
        self._sweep = sweep
        self._worker = Worker(
            using.database,
            using.providers,
            EngineClock(using.clock, glance=min(GLANCE, look_every)),
            kinds={
                purchases.JOB: JobKind(follow_purchases, _PURCHASES_LONGEST_RUN, lease=_LEASE),
                offers.JOB: JobKind(follow_offers, _OFFERS_LONGEST_RUN, lease=_LEASE),
                atlas_mailboxes.RENEWAL_JOB: RowJobKind(
                    follow_mailboxes, _MAILBOXES_LONGEST_RUN, lease=_LEASE
                ),
            },
            cloud_computer=using.cloud_computer,
            ran=passed,
        )

    def wake(self) -> None:
        """As the engine starts: purchases left waiting are followed at once."""
        purchases.wake_if_under_way(self._using.database, now=self._using.clock().timestamp())

    async def look(self) -> None:
        """One look: each look's own chores first (chat approval cards that expired), then the
        due jobs, each run saying it passed as it ends."""
        self._sweep()
        await self._worker.look()
