"""The lifecycle of a Wake-up before its work, and of a yes that failed on a card of Atlas's own
work, by Atlas's one try of its own."""

from typing import Literal

from atlas.store.lifecycle import Lifecycle

type WakeUpStage = Literal["pending", "waiting", "held", "admitted", "cancelled"]

type WakeUpGroup = Literal["unadmitted", "handled"]

# A change is kept pending (`observations.receive`); a promise's settling is kept already admitted
# (`promise_observations.settle`). `observations` writes every move.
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
        # The routine the user chose takes it over (`observations.taken_over`, `event_choices`), or
        # a joined observation whose task stopped or failed before any run returns to `pending`
        # (`observations.release_unread`). A cancel never reaches an admitted change.
        "admitted": ("admitted", "pending"),
        "cancelled": (),
    },
    groups={
        "unadmitted": ("pending", "waiting", "held"),
        "handled": ("admitted", "cancelled"),
    },
    starts=("pending", "admitted"),
    rests=("waiting", "held", "admitted", "cancelled"),
    literals=("atlas.store.proactive_lifecycles.WakeUpStage",),
)

type RetryStage = Literal["none", "due", "going", "went", "failed_again", "unknown", "not_tried"]

type RetryGroup = Literal["over"]

# Kept due by `failed_yeses` when Atlas can tell whether a try went (`checked_sends.checked`),
# else none.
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
    groups={"over": ("none", "went", "failed_again", "not_tried")},
    starts=("none", "due"),
    rests=("none", "went", "failed_again", "unknown", "not_tried"),
    literals=("atlas.store.proactive_lifecycles.RetryStage",),
)
