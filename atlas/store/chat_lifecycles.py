"""The lifecycles of what a chat holds besides its turns: its work area and each of its cards',
a Secret request it asked, a demonstration it was shown (Teach), and a compaction of its history.
Declared as `atlas.store.lifecycles` declares the rest, and listed in its `DECLARED`."""

from typing import Literal, Never

from atlas.store.lifecycle import Lifecycle
from atlas.work_areas import WorkArea


def _set_once(table: str) -> Lifecycle[WorkArea | Literal["unset"], Never]:
    """`table.area`, set once: no later rule moves it, so working out an area twice ends the same
    as once."""
    return Lifecycle[WorkArea | Literal["unset"], Never](
        table=table,
        column="area",
        moves={
            "unset": ("make", "sales", "marketing", "finance", "operations"),
            "make": (),
            "sales": (),
            "marketing": (),
            "finance": (),
            "operations": (),
        },
        groups={},
        starts=("unset",),
        rests=("unset", "make", "sales", "marketing", "finance", "operations"),
        literals=("atlas.work_areas.WorkArea",),
        unset="unset",
    )


# A chat's work area (`chat_areas.started_from`, `chat_areas.place`); the same move writes
# who chose it (`sessions.area_from`), so that is set once too.
WORK_AREAS = _set_once("sessions")
# A card's own work area, as its rules give it when it is made (`work_area_rules.card_made`).
CARD_WORK_AREAS = _set_once("approvals")

type SecretRequestState = Literal["waiting", "saved", "declined", "ended"]

# A Secret request is asked waiting (`secret_requests.ask`), and settles once
# (`secret_requests.settle`): saved by the user's Submit, declined by Dismiss, or ended with the
# work it was asked for (`api.secret_requests`).
SECRET_REQUESTS = Lifecycle[SecretRequestState, Never](
    table="secret_requests",
    column="state",
    moves={"waiting": ("saved", "declined", "ended"), "saved": (), "declined": (), "ended": ()},
    groups={},
    starts=("waiting",),
    # A waiting request waits on the user, or on the work it was asked for.
    rests=("waiting", "saved", "declined", "ended"),
    literals=(
        "atlas.api.contracts.cloud_secrets.SecretRequestState",
        "atlas.store.secret_requests.State",
        "atlas.store.chat_lifecycles.SecretRequestState",
    ),
)

type CompactionOutcome = Literal[
    "started", "failed", "summarized", "applied", "stale", "rejected", "pruned", "tidied"
]

# How a compaction of a chat at one boundary (its row's key) last went, as the harness's
# compression records it (`harness.compression`). Not written once: a boundary is tried again
# under the same row. None of its writers goes through `move`; each matches the boundary alone.
# `tidied` was written only on 2026-10-15 (1750a7419 to 9eb01e36d) and stays for rows from then.
COMPACTION_ATTEMPTS = Lifecycle[CompactionOutcome, Never](
    table="compaction_attempts",
    column="outcome",
    key="boundary",
    moves={
        # A try's summary failed or came back (`_attempt_summary`); and, from any outcome, tried
        # again at the same boundary (its upsert), ended by an error (`rejected`) or pruned
        # instead of summarized (`pruned`, `_diagnostic`).
        "started": ("started", "failed", "summarized", "rejected", "pruned"),
        "failed": ("started", "rejected", "pruned"),
        # Written into the chat, or found out of date (`compress`).
        "summarized": ("applied", "stale", "started", "rejected", "pruned"),
        "applied": ("started", "rejected", "pruned"),
        "stale": ("started", "rejected", "pruned"),
        "rejected": ("started", "rejected", "pruned"),
        "pruned": ("started", "rejected", "pruned"),
        "tidied": ("started", "rejected", "pruned"),
    },
    groups={},
    # `tidied` rows are those 2026-10-15 left.
    starts=("started", "tidied"),
    # A summary owes its writing into the chat.
    rests=("failed", "applied", "stale", "rejected", "pruned", "tidied"),
    literals=("atlas.store.chat_lifecycles.CompactionOutcome",),
)

type DemonstrationState = Literal[
    "recording",
    "captured",
    "learning",
    "cancelled",
    "failed",
    "generating",
    "draft",
    "saving",
    "saved",
]

# A demonstration is recorded (`api.teaching.start`); `demonstrations.change` moves it, fenced on
# the states its caller names. The wire's `TeachingState` spells the live five
# (`teaching_processor.LIVE_STATES`); one of the four from before shows as cancelled
# (`api.teaching`).
DEMONSTRATIONS = Lifecycle[DemonstrationState, Never](
    table="demonstrations",
    column="state",
    moves={
        # Published by the cloud computer (`teaching_processor._published`); its recording
        # couldn't start (`teaching.start`) or failed (`_fail`); discarded (`discard`).
        "recording": ("captured", "failed", "cancelled"),
        # Published again; learned from in the chat (`learn`); failed; discarded.
        "captured": ("captured", "learning", "failed", "cancelled"),
        "learning": ("failed", "cancelled"),
        # Discarded again (`discard` takes every state).
        "cancelled": ("cancelled",),
        "failed": ("cancelled",),
        # From when a demonstration became a draft skill Atlas saved (`_OLD_STATES`); no longer
        # written, and only discarded.
        "generating": ("cancelled",),
        "draft": ("cancelled",),
        "saving": ("cancelled",),
        "saved": ("cancelled",),
    },
    groups={},
    # The four from before are rows an older release left.
    starts=("recording", "generating", "draft", "saving", "saved"),
    # A captured demonstration waits on the user's choice to learn from it.
    rests=("captured", "cancelled", "failed", "generating", "draft", "saving", "saved"),
    literals=("atlas.store.chat_lifecycles.DemonstrationState",),
)
