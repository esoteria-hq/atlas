"""The lifecycle of a Wake-up before its work: the change it was woken by, kept as an Observation,
from when it is kept until it starts work or never will; and of a yes that failed on a card of
Atlas's own work, by Atlas's one try of its own. Declared as `atlas.store.lifecycles` declares the
rest, and listed in its `DECLARED`."""

from typing import Literal

from atlas.store.lifecycle import Lifecycle

type WakeUpStage = Literal["pending", "waiting", "held", "admitted", "cancelled"]

type WakeUpGroup = Literal["unadmitted", "handled"]

# A change is kept pending (`observations.receive`); a promise's settling is kept already admitted
# (`promise_observations.settle`). `observations` writes every move, and with it the five columns
# the release before reads the stage from (`admitted`, `task_id`, `closed_reason`,
# `waiting_reason` with `waiting_since`, `held_owners`); a trigger keeps the stage in step when that
# release writes them (202611101600_wake_ups_have_one_stage.sql). Grok Bot keeps one end record,
# its status and whether it wakes (~/code/atlas-studies/grokbot/PROACTIVITY.md:87-89).
WAKE_UPS = Lifecycle[WakeUpStage, WakeUpGroup](
    table="proactive_observations",
    column="stage",
    moves={
        # Waits, saying why (`observations.waiting`, `waiting_on`); set aside for its paused
        # routines (`hold`); starts work (`admit`: `events.enqueue`, `event_dispatch`); never
        # becomes work (`cancel`).
        "pending": ("waiting", "held", "admitted", "cancelled"),
        # Waits for another reason; set aside; starts work; never becomes work.
        "waiting": ("waiting", "held", "admitted", "cancelled"),
        # Set aside again, or its reason to wait changed (it stays held for its routines);
        # starts work once one of them changed; never becomes work.
        "held": ("held", "admitted", "cancelled"),
        # The routine the user chose takes it over (`observations.taken_over`, `event_choices`).
        # A cancel never reaches it: the work it woke went ahead.
        "admitted": ("admitted",),
        "cancelled": (),
    },
    groups={
        # Not yet work, nor dropped: what `observations.pending` and a round's waiting Wake-ups
        # are drawn from (the release before's `admitted=0`).
        "unadmitted": ("pending", "waiting", "held"),
        # Became work, or never will (the release before's `admitted=1`).
        "handled": ("admitted", "cancelled"),
    },
    starts=("pending", "admitted"),
    # Held waits on its routines, which only the user resumes; waiting, on its reason, which may
    # be the user's (proactivity off, an app switched off, an account to reconnect,
    # `source_observers`).
    rests=("waiting", "held", "admitted", "cancelled"),
    literals=("atlas.store.proactive_lifecycles.WakeUpStage",),
)

type RetryStage = Literal["none", "due", "going", "went", "failed_again", "unknown", "not_tried"]

type RetryGroup = Literal["over"]

# A yes that failed on a card of Atlas's own work, by Atlas's one try of its own
# (`failed_yeses`): due when Atlas can tell whether a try went, so trying never sends twice (a
# checked send, `checked_sends.checked`), else none, which only the user's Try again carries on.
FAILED_YESES = Lifecycle[RetryStage, RetryGroup](
    table="failed_yeses",
    column="retry",
    key="card_id",
    moves={
        # The user's own Try again went.
        "none": ("went",),
        # Atlas's try begins (`failed_yeses.claim`); the user's own Try again went first; or the
        # card no longer waits on a try (dismissed, its work stopped).
        "due": ("going", "went", "not_tried"),
        # How Atlas's try ended.
        "going": ("went", "failed_again", "unknown"),
        # Atlas found out, or the user said, how a try it couldn't tell ended.
        "unknown": ("went", "failed_again"),
        "went": (),
        "failed_again": (),
        "not_tried": (),
    },
    # Atlas's own try is behind it, or never was to come.
    groups={"over": ("none", "went", "failed_again", "not_tried")},
    starts=("none", "due"),
    # Unknown waits on the user's answer to "did it go?", as its card does.
    rests=("none", "went", "failed_again", "unknown", "not_tried"),
    literals=("atlas.store.proactive_lifecycles.RetryStage",),
)
