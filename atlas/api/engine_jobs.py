"""The jobs the engine (`atlas serve`) runs itself, beside `atlas worker`'s: `link.purchases`, which
follows the rep's Link purchases and pays for those they allow on the cloud computer, which only
the engine reaches, publishing each purchase card's change to the rep at once
(docs/adr/2026-10-12-the-engine-runs-the-link-purchases-job.md); and `calendar.offers`, which
reads the replies to times the rep offered and proposes the booking card when a guest picks one,
publishing it to the rep at once (`offer_replies`); and `atlas_mailboxes.renewal`, a job for each
Atlas mailbox purchase, which offers to renew the mailboxes a week before they end and ends them
when they end unrenewed (`approvals.mailbox_ends`), publishing its cards at once.

They are rows in the profile's `jobs` table like the worker's, claimed and recorded by the same
`Worker`, which runs only the kinds it is given: the engine's worker these, `atlas worker` the
built-in ones, so neither runs the other's. The engine's list of its own work (`api.own_work`)
wakes them as it starts (`wake`) and looks for the due ones every `look_every` seconds (`look`).
"""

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

# How long a job the engine is running stays held once the engine stops renewing it (it crashed;
# stopping, it lets go at once). While a run goes on, the worker renews it every third of this,
# so the engine's event loop would have to be blocked for over three minutes for another worker to
# take the job from a run still going; a crashed engine's job waits this long to be taken up.
_LEASE = timedelta(minutes=5)
# The longest a run of each engine job may honestly take, past which it is cut off as stuck:
# a purchases run pays each purchase the user allowed in turn, each waiting for the cloud
# computer to wake and give it a turn and then up to 90 seconds to fill and pay, while Link's
# spend request lasts 30 minutes. Cut off, a purchase it was paying ends unknown at the next run,
# never paid twice.
_PURCHASES_LONGEST_RUN = timedelta(minutes=30)
# An offers run reads each open offer's thread from the user's mail, and has the model read a new
# reply: a few calls per offer, each with its own timeout.
_OFFERS_LONGEST_RUN = timedelta(minutes=10)
# A mailbox renewal run follows one order of Atlas mailboxes: it proposes the renewal, or pauses
# the campaigns sending from them and cancels them at the supplier, each call with its own timeout.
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
        # Each look's own chores first (chat approval cards that expired).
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
