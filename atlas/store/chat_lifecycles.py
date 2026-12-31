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


_ALL_AREA_STATES: tuple[WorkArea | Literal["unset"], ...] = (
    "unset",
    "make",
    "sales",
    "marketing",
    "finance",
    "operations",
)


# A chat's work area (`chat_areas.started_from`, `chat_areas.place`, `chat_areas.choose`):
# automatic rules move only from "unset"; the user may reclassify a chat to any area or clear it.
WORK_AREAS = Lifecycle[WorkArea | Literal["unset"], Never](
    table="sessions",
    column="area",
    moves={state: _ALL_AREA_STATES for state in _ALL_AREA_STATES},
    groups={},
    starts=("unset",),
    rests=_ALL_AREA_STATES,
    literals=("atlas.work_areas.WorkArea",),
    unset="unset",
)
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
    rests=("waiting", "saved", "declined", "ended"),
    literals=(
        "atlas.api.contracts.cloud_secrets.SecretRequestState",
        "atlas.store.secret_requests.State",
        "atlas.store.chat_lifecycles.SecretRequestState",
    ),
)

type OnePasswordRequestStatus = Literal[
    "pending", "approved", "declined", "expired", "ended", "filling", "filled", "failed"
]

ONEPASSWORD_LOGIN_REQUESTS = Lifecycle[OnePasswordRequestStatus, Never](
    table="onepassword_login_requests",
    column="status",
    moves={
        "pending": ("approved", "declined", "expired", "ended"),
        "approved": ("filling", "expired", "ended"),
        "filling": ("filled", "failed", "expired", "ended"),
        "failed": ("filling", "approved", "ended"),
        "declined": (),
        "expired": (),
        "ended": (),
        "filled": (),
    },
    groups={},
    starts=("pending",),
    rests=("declined", "expired", "ended", "filled", "failed"),
    literals=(
        "atlas.api.contracts.onepassword.OnePasswordRequestStatus",
        "atlas.store.onepassword_broker.RequestStatus",
        "atlas.store.chat_lifecycles.OnePasswordRequestStatus",
    ),
)

type CompactionOutcome = Literal[
    "started", "failed", "summarized", "applied", "stale", "rejected", "pruned", "tidied"
]

# How a compaction of a chat at one boundary (its row's key) last went, as the harness's
# compression records it (`harness.compression`). Not written once: a boundary is tried again
# under the same row. None of its writers goes through `move`; each matches the boundary alone.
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
    starts=("started", "tidied"),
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
# the states its caller names.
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
    starts=("recording", "generating", "draft", "saving", "saved"),
    rests=("captured", "cancelled", "failed", "generating", "draft", "saving", "saved"),
    literals=("atlas.store.chat_lifecycles.DemonstrationState",),
)

type TeammateOutcomeStatus = Literal[
    "proposed",
    "scoping",
    "awaiting_approval",
    "running",
    "paused_budget",
    "completed",
    "stopped",
]
type TeammateOutcomeGroup = Literal["active", "closed"]

# A Teammate Outcome starts proposed (`teammate_outcomes.propose_metric`) and progresses through
# scoping, approval, active running/budget-paused work, and terminal completion or stop.
TEAMMATE_OUTCOMES = Lifecycle[TeammateOutcomeStatus, TeammateOutcomeGroup](
    table="teammate_outcomes",
    column="status",
    moves={
        "proposed": ("proposed", "scoping", "completed", "stopped"),
        "scoping": ("scoping", "awaiting_approval", "completed", "stopped"),
        "awaiting_approval": (
            "scoping",
            "awaiting_approval",
            "running",
            "paused_budget",
            "completed",
            "stopped",
        ),
        "running": ("running", "paused_budget", "completed", "stopped"),
        "paused_budget": ("paused_budget", "running", "completed", "stopped"),
        "completed": (),
        "stopped": (),
    },
    groups={
        "active": ("proposed", "scoping", "awaiting_approval", "running", "paused_budget"),
        "closed": ("completed", "stopped"),
    },
    starts=("proposed",),
    rests=(
        "proposed",
        "scoping",
        "awaiting_approval",
        "running",
        "paused_budget",
        "completed",
        "stopped",
    ),
    literals=(
        "atlas.api.contracts.teammate_outcomes.OutcomeStatus",
        "atlas.store.teammate_outcome_models.OutcomeStatus",
        "atlas.store.chat_lifecycles.TeammateOutcomeStatus",
    ),
)

type TeammateOutcomeCardState = Literal["pending", "approved", "declined", "superseded"]

# An inline Outcome decision card starts pending and settles once (approved, declined, or
# superseded by a newer revision or direct end).
TEAMMATE_OUTCOME_CARDS = Lifecycle[TeammateOutcomeCardState, Never](
    table="teammate_outcome_cards",
    column="state",
    moves={
        "pending": ("approved", "declined", "superseded"),
        "approved": (),
        "declined": (),
        "superseded": (),
    },
    groups={},
    starts=("pending",),
    rests=("pending", "approved", "declined", "superseded"),
    literals=(
        "atlas.api.contracts.teammate_outcomes.OutcomeCardState",
        "atlas.store.teammate_outcome_models.OutcomeCardState",
        "atlas.store.chat_lifecycles.TeammateOutcomeCardState",
    ),
)
